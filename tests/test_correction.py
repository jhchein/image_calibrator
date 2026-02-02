"""Unit tests for correction module."""

import numpy as np
import pytest

from image_calibrator.correction import (
    _build_lut,
    _check_monotonicity,
    _compute_white_balance,
    _detect_color_cast,
    _enforce_monotonicity,
    apply_correction,
    compute_correction,
)
from image_calibrator.models import ChannelCurve, CorrectionParams, PatchMeasurement


class TestComputeCorrection:
    """Tests for compute_correction function."""

    def test_requires_minimum_patches(self):
        """Raises error with fewer than 2 patches."""
        patches = [
            PatchMeasurement(
                name="white",
                expected_rgb=(255, 255, 255),
                measured_rgb=(240, 240, 240),
            )
        ]

        with pytest.raises(ValueError, match="at least 2"):
            compute_correction(patches)

    def test_requires_black_and_white(self):
        """Raises error without black and white patches."""
        patches = [
            PatchMeasurement(
                name="dark_gray",
                expected_rgb=(90, 90, 90),
                measured_rgb=(85, 85, 85),
            ),
            PatchMeasurement(
                name="mid_gray",
                expected_rgb=(128, 128, 128),
                measured_rgb=(120, 120, 120),
            ),
        ]

        with pytest.raises(ValueError, match="black and white"):
            compute_correction(patches)

    def test_returns_correction_params(self):
        """Returns valid CorrectionParams."""
        patches = [
            PatchMeasurement(
                name="black",
                expected_rgb=(30, 30, 30),
                measured_rgb=(25, 25, 25),
            ),
            PatchMeasurement(
                name="white",
                expected_rgb=(255, 255, 255),
                measured_rgb=(240, 240, 240),
            ),
        ]

        result = compute_correction(patches)

        assert isinstance(result, CorrectionParams)
        assert "R" in result.channel_curves
        assert "G" in result.channel_curves
        assert "B" in result.channel_curves

    def test_detects_warm_color_cast(self):
        """Detects warm color cast when R > B."""
        patches = [
            PatchMeasurement(
                name="black",
                expected_rgb=(30, 30, 30),
                measured_rgb=(30, 30, 30),
            ),
            PatchMeasurement(
                name="white",
                expected_rgb=(255, 255, 255),
                measured_rgb=(250, 230, 210),  # Warm: R > B by 40
            ),
        ]

        result = compute_correction(patches)

        assert result.color_cast == "warm"

    def test_detects_cool_color_cast(self):
        """Detects cool color cast when B > R."""
        patches = [
            PatchMeasurement(
                name="black",
                expected_rgb=(30, 30, 30),
                measured_rgb=(30, 30, 30),
            ),
            PatchMeasurement(
                name="white",
                expected_rgb=(255, 255, 255),
                measured_rgb=(210, 230, 250),  # Cool: B > R by 40
            ),
        ]

        result = compute_correction(patches)

        assert result.color_cast == "cool"

    def test_warns_on_overexposure(self):
        """Warns when white patch is clipped."""
        patches = [
            PatchMeasurement(
                name="black",
                expected_rgb=(30, 30, 30),
                measured_rgb=(30, 30, 30),
            ),
            PatchMeasurement(
                name="white",
                expected_rgb=(255, 255, 255),
                measured_rgb=(255, 255, 255),  # Clipped
            ),
        ]

        result = compute_correction(patches)

        assert "overexposed" in result.warnings


class TestEnforceMonotonicity:
    """Tests for monotonicity enforcement."""

    def test_already_monotonic(self):
        """Leaves monotonic curves unchanged."""
        points = [(0, 0), (100, 100), (200, 200)]
        result = _enforce_monotonicity(points)
        assert result == points

    def test_fixes_non_monotonic(self):
        """Fixes non-monotonic curve."""
        points = [(0, 0), (100, 150), (200, 100)]  # 100 < 150
        result = _enforce_monotonicity(points)

        # Third point should be raised to 150
        assert result == [(0, 0), (100, 150), (200, 150)]

    def test_handles_single_point(self):
        """Handles single point."""
        points = [(128, 128)]
        result = _enforce_monotonicity(points)
        assert result == points


class TestBuildLut:
    """Tests for LUT building."""

    def test_identity_for_empty_points(self):
        """Empty points produce identity LUT."""
        lut = _build_lut([])
        expected = np.arange(256, dtype=np.uint8)
        np.testing.assert_array_equal(lut, expected)

    def test_lut_shape(self):
        """LUT has 256 entries."""
        points = [(0, 0), (128, 128), (255, 255)]
        lut = _build_lut(points)
        assert lut.shape == (256,)
        assert lut.dtype == np.uint8

    def test_interpolation(self):
        """Values are interpolated correctly."""
        points = [(0, 0), (255, 255)]  # Identity
        lut = _build_lut(points)

        assert lut[0] == 0
        assert lut[128] == 128
        assert lut[255] == 255

    def test_nonlinear_curve(self):
        """Non-linear curve is interpolated."""
        points = [(0, 0), (128, 200), (255, 255)]
        lut = _build_lut(points)

        # Midpoint should be boosted
        assert lut[128] == 200
        # Values in between are interpolated
        assert lut[64] > 64  # Boosted region


class TestApplyCorrection:
    """Tests for apply_correction function."""

    def test_preserves_shape(self):
        """Output has same shape as input."""
        image = np.random.randint(0, 256, (100, 150, 3), dtype=np.uint8)
        params = CorrectionParams(
            white_balance_factors=(1.0, 1.0, 1.0),
            channel_curves={
                "R": ChannelCurve("R", [(0, 0), (255, 255)]),
                "G": ChannelCurve("G", [(0, 0), (255, 255)]),
                "B": ChannelCurve("B", [(0, 0), (255, 255)]),
            },
        )

        result = apply_correction(image, params)

        assert result.shape == image.shape
        assert result.dtype == np.uint8

    def test_identity_correction(self):
        """Identity curves leave image unchanged."""
        image = np.random.randint(0, 256, (100, 150, 3), dtype=np.uint8)
        params = CorrectionParams(
            white_balance_factors=(1.0, 1.0, 1.0),
            channel_curves={
                "R": ChannelCurve("R", [(0, 0), (255, 255)]),
                "G": ChannelCurve("G", [(0, 0), (255, 255)]),
                "B": ChannelCurve("B", [(0, 0), (255, 255)]),
            },
        )

        result = apply_correction(image, params)

        np.testing.assert_array_equal(result, image)

    def test_boost_correction(self):
        """Boost curve increases values."""
        # Dark gray image
        image = np.full((10, 10, 3), 100, dtype=np.uint8)

        # Curve that boosts midtones
        params = CorrectionParams(
            white_balance_factors=(1.0, 1.0, 1.0),
            channel_curves={
                "R": ChannelCurve("R", [(0, 0), (100, 150), (255, 255)]),
                "G": ChannelCurve("G", [(0, 0), (100, 150), (255, 255)]),
                "B": ChannelCurve("B", [(0, 0), (100, 150), (255, 255)]),
            },
        )

        result = apply_correction(image, params)

        # All values should be boosted to 150
        assert np.all(result == 150)


class TestCheckMonotonicity:
    """Tests for monotonicity checking."""

    def test_monotonic_returns_true(self):
        """Returns True for monotonic patches."""
        patches = {
            "black": PatchMeasurement("black", (30, 30, 30), (30, 30, 30)),
            "mid_gray": PatchMeasurement("mid_gray", (128, 128, 128), (130, 130, 130)),
            "white": PatchMeasurement("white", (255, 255, 255), (250, 250, 250)),
        }

        assert _check_monotonicity(patches) is True

    def test_non_monotonic_returns_false(self):
        """Returns False for non-monotonic patches."""
        patches = {
            "black": PatchMeasurement("black", (30, 30, 30), (100, 100, 100)),
            "mid_gray": PatchMeasurement("mid_gray", (128, 128, 128), (50, 50, 50)),  # Darker than black!
            "white": PatchMeasurement("white", (255, 255, 255), (200, 200, 200)),
        }

        assert _check_monotonicity(patches) is False


class TestComputeWhiteBalance:
    """Tests for white balance computation."""

    def test_neutral_white(self):
        """Perfect white gives factors of 1.0."""
        wb = _compute_white_balance((255, 255, 255))
        assert wb == (1.0, 1.0, 1.0)

    def test_warm_white(self):
        """Warm white has higher B factor."""
        wb = _compute_white_balance((255, 230, 200))
        assert wb[0] == 1.0  # R factor
        assert wb[1] > 1.0   # G factor (needs boost)
        assert wb[2] > wb[1]  # B factor (needs more boost)


class TestDetectColorCast:
    """Tests for color cast detection."""

    def test_neutral(self):
        """Neutral white has no cast."""
        assert _detect_color_cast((240, 240, 240)) is None

    def test_warm(self):
        """Warm lighting detected."""
        assert _detect_color_cast((255, 220, 200)) == "warm"

    def test_cool(self):
        """Cool lighting detected."""
        assert _detect_color_cast((200, 220, 255)) == "cool"
