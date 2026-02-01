"""Tests for the refactored clean API.

Tests the new dataclasses and functions:
- PositionalSample, CardSamples, OrientationResult
- ToneCurvePoint, CorrectionInput
- sample_card(), detect_orientation(), build_correction_input()
- compute_correction_from_input()
"""

import numpy as np
import pytest

from image_calibrator.correction import build_tone_lut, compute_correction_from_input
from image_calibrator.detection import build_correction_input, build_patch_diagnostics, detect_orientation, sample_card
from image_calibrator.errors import CalibrationError
from image_calibrator.models import CardSamples, GradientInfo, PositionalSample, ToneCurvePoint

# =============================================================================
# Test Data Fixtures
# =============================================================================


@pytest.fixture
def correct_orientation_samples() -> CardSamples:
    """Card samples with correct orientation (Platinum on left)."""
    return CardSamples(
        left=PositionalSample(position="left", rgb=(180, 180, 180)),  # Platinum (darkest)
        middle=PositionalSample(position="middle", rgb=(240, 240, 240)),  # Off-white
        right=PositionalSample(position="right", rgb=(250, 250, 250)),  # White (brightest)
        gradient=GradientInfo(slope=0.0, confidence=1.0),
    )


@pytest.fixture
def flipped_orientation_samples() -> CardSamples:
    """Card samples with 180° flipped orientation (Platinum on right)."""
    return CardSamples(
        left=PositionalSample(position="left", rgb=(250, 250, 250)),  # White
        middle=PositionalSample(position="middle", rgb=(240, 240, 240)),  # Off-white
        right=PositionalSample(position="right", rgb=(180, 180, 180)),  # Platinum (darkest)
        gradient=GradientInfo(slope=0.0, confidence=1.0),
    )


@pytest.fixture
def ambiguous_samples() -> CardSamples:
    """Card samples with middle being darkest (ambiguous)."""
    return CardSamples(
        left=PositionalSample(position="left", rgb=(240, 240, 240)),
        middle=PositionalSample(position="middle", rgb=(180, 180, 180)),  # Middle is darkest!
        right=PositionalSample(position="right", rgb=(250, 250, 250)),
        gradient=GradientInfo(slope=0.0, confidence=1.0),
    )


@pytest.fixture
def warm_lighting_samples() -> CardSamples:
    """Card samples under warm lighting with color cast."""
    return CardSamples(
        left=PositionalSample(position="left", rgb=(200, 185, 170)),  # Platinum with warm cast
        middle=PositionalSample(position="middle", rgb=(245, 230, 215)),  # Off-white
        right=PositionalSample(position="right", rgb=(255, 240, 225)),  # White
        gradient=GradientInfo(slope=0.01, confidence=0.8),
    )


# =============================================================================
# PositionalSample Tests
# =============================================================================


class TestPositionalSample:
    def test_brightness_computed(self):
        sample = PositionalSample(position="left", rgb=(100, 150, 200))
        assert sample.brightness == 150.0  # mean of 100, 150, 200

    def test_brightness_used_as_luminance(self):
        sample = PositionalSample(position="left", rgb=(100, 150, 200))
        # brightness = mean = 150.0
        assert int(sample.brightness) == 150


# =============================================================================
# CardSamples Tests
# =============================================================================


class TestCardSamples:
    def test_by_brightness_ascending(self, correct_orientation_samples):
        samples = correct_orientation_samples
        ordered = samples.by_brightness()

        # Should be sorted darkest to brightest
        assert ordered[0].position == "left"  # Platinum (180)
        assert ordered[1].position == "middle"  # Off-white (240)
        assert ordered[2].position == "right"  # White (250)

    def test_by_brightness_flipped(self, flipped_orientation_samples):
        samples = flipped_orientation_samples
        ordered = samples.by_brightness()

        # Darkest is on right (Platinum)
        assert ordered[0].position == "right"  # Platinum (180)
        assert ordered[1].position == "middle"  # Off-white (240)
        assert ordered[2].position == "left"  # White (250)


# =============================================================================
# Orientation Detection Tests
# =============================================================================


class TestDetectOrientation:
    def test_correct_orientation(self, correct_orientation_samples):
        result = detect_orientation(correct_orientation_samples)

        assert result.flipped_180 is False
        assert result.platinum_position == "left"
        assert result.confidence > 0

    def test_flipped_orientation(self, flipped_orientation_samples):
        result = detect_orientation(flipped_orientation_samples)

        assert result.flipped_180 is True
        assert result.platinum_position == "right"
        assert result.confidence > 0

    def test_ambiguous_raises_error(self, ambiguous_samples):
        with pytest.raises(CalibrationError) as exc_info:
            detect_orientation(ambiguous_samples)

        assert "ambiguous" in str(exc_info.value).lower()

    def test_brightness_order_tracking(self, flipped_orientation_samples):
        result = detect_orientation(flipped_orientation_samples)

        # Should track which positions have which brightness ranks
        assert result.brightness_order[0] == "right"  # darkest
        assert result.brightness_order[2] == "left"  # brightest


# =============================================================================
# Correction Input Building Tests
# =============================================================================


class TestBuildCorrectionInput:
    def test_correct_orientation_mapping(self, correct_orientation_samples):
        orientation = detect_orientation(correct_orientation_samples)
        correction_input = build_correction_input(correct_orientation_samples, orientation)

        # White is on the right
        assert correction_input.white_rgb == (250, 250, 250)

        # Tone points should be monotonically sorted by measured luminance
        luminances = [p.measured for p in correction_input.tone_points]
        assert luminances == sorted(luminances), "Tone points must be sorted by measured"

    def test_flipped_orientation_mapping(self, flipped_orientation_samples):
        orientation = detect_orientation(flipped_orientation_samples)
        correction_input = build_correction_input(flipped_orientation_samples, orientation)

        # White is on the left (flipped)
        assert correction_input.white_rgb == (250, 250, 250)

    def test_tone_points_monotonic(self, warm_lighting_samples):
        orientation = detect_orientation(warm_lighting_samples)
        correction_input = build_correction_input(warm_lighting_samples, orientation)

        # Verify monotonicity
        for i in range(len(correction_input.tone_points) - 1):
            assert correction_input.tone_points[i].measured <= correction_input.tone_points[i + 1].measured
            assert correction_input.tone_points[i].target <= correction_input.tone_points[i + 1].target

    def test_tone_points_have_labels(self, correct_orientation_samples):
        orientation = detect_orientation(correct_orientation_samples)
        correction_input = build_correction_input(correct_orientation_samples, orientation)

        # Each point should have a source label for diagnostics
        labels = {p.source for p in correction_input.tone_points}
        assert "platinum" in labels
        assert "white" in labels


# =============================================================================
# Patch Diagnostics Tests
# =============================================================================


class TestBuildPatchDiagnostics:
    def test_correct_orientation_labels(self, correct_orientation_samples):
        orientation = detect_orientation(correct_orientation_samples)
        patches = build_patch_diagnostics(correct_orientation_samples, orientation)

        # Should return list of PatchMeasurement with correct labels
        patch_dict = {p.name: p for p in patches}

        assert patch_dict["platinum"].card_position == "left"
        assert patch_dict["off_white"].card_position == "middle"
        assert patch_dict["white"].card_position == "right"

    def test_flipped_orientation_labels(self, flipped_orientation_samples):
        orientation = detect_orientation(flipped_orientation_samples)
        patches = build_patch_diagnostics(flipped_orientation_samples, orientation)

        patch_dict = {p.name: p for p in patches}

        # Flipped: platinum is on right, white is on left
        assert patch_dict["platinum"].card_position == "right"
        assert patch_dict["white"].card_position == "left"


# =============================================================================
# Correction Computation Tests
# =============================================================================


class TestComputeCorrectionFromInput:
    def test_white_balance_factors(self, correct_orientation_samples):
        orientation = detect_orientation(correct_orientation_samples)
        correction_input = build_correction_input(correct_orientation_samples, orientation)

        params = compute_correction_from_input(correction_input)

        # White measured is (250, 250, 250), target is (255, 255, 255)
        # Factor should be 255/250 = 1.02 for each channel
        assert len(params.white_balance_factors) == 3
        for factor in params.white_balance_factors:
            assert 1.0 <= factor <= 1.1  # Should be close to 1.02

    def test_warm_lighting_correction(self, warm_lighting_samples):
        orientation = detect_orientation(warm_lighting_samples)
        correction_input = build_correction_input(warm_lighting_samples, orientation)

        params = compute_correction_from_input(correction_input)

        # Warm lighting: R > G > B, so B factor should be highest
        r_factor, g_factor, b_factor = params.white_balance_factors
        assert b_factor > g_factor > r_factor


# =============================================================================
# Tone LUT Tests
# =============================================================================


class TestBuildToneLut:
    def test_monotonicity_enforced(self):
        # Points that would create non-monotonic curve if not enforced
        points = [
            ToneCurvePoint(measured=0, target=0, measured_rgb=(0, 0, 0), target_rgb=(0, 0, 0), source="black"),
            ToneCurvePoint(
                measured=180, target=179, measured_rgb=(180, 180, 180), target_rgb=(179, 179, 179), source="platinum"
            ),
            ToneCurvePoint(
                measured=220, target=255, measured_rgb=(220, 220, 220), target_rgb=(255, 255, 255), source="white"
            ),
            ToneCurvePoint(
                measured=218, target=242, measured_rgb=(218, 218, 218), target_rgb=(242, 242, 242), source="off_white"
            ),
        ]

        # Should sort by measured value
        sorted_points = sorted(points, key=lambda p: p.measured)
        lut = build_tone_lut(sorted_points)

        # LUT should be monotonically non-decreasing
        for i in range(255):
            assert lut[i] <= lut[i + 1], f"LUT not monotonic at {i}: {lut[i]} > {lut[i + 1]}"

    def test_basic_mapping(self):
        points = [
            ToneCurvePoint(measured=0, target=0, measured_rgb=(0, 0, 0), target_rgb=(0, 0, 0), source="black"),
            ToneCurvePoint(
                measured=128, target=128, measured_rgb=(128, 128, 128), target_rgb=(128, 128, 128), source="mid"
            ),
            ToneCurvePoint(
                measured=255, target=255, measured_rgb=(255, 255, 255), target_rgb=(255, 255, 255), source="white"
            ),
        ]

        lut = build_tone_lut(points)

        # Identity mapping
        assert lut[0] == 0
        assert lut[128] == 128
        assert lut[255] == 255


# =============================================================================
# Integration Test with Synthetic Card Image
# =============================================================================


class TestSampleCardIntegration:
    def test_sample_card_returns_card_samples(self):
        """Test sample_card with a synthetic gradient card image."""
        # Create a synthetic 800x566 card image with 3 patches
        card = np.zeros((566, 800, 3), dtype=np.uint8)

        # Left third: dark gray (Platinum)
        card[:, :267] = [180, 180, 180]

        # Middle third: light gray (Off-white)
        card[:, 267:534] = [240, 240, 240]

        # Right third: near white (White)
        card[:, 534:] = [250, 250, 250]

        # Sample the card - returns (CardSamples, debug_image)
        samples, _ = sample_card(card)

        assert isinstance(samples, CardSamples)
        assert samples.left.position == "left"
        assert samples.middle.position == "middle"
        assert samples.right.position == "right"

        # Brightness should reflect the patches
        assert samples.left.brightness < samples.middle.brightness < samples.right.brightness

    def test_full_pipeline_synthetic(self):
        """Test full pipeline: sample → orient → build_input → compute_correction."""
        # Synthetic card with warm color cast
        card = np.zeros((566, 800, 3), dtype=np.uint8)

        # BGR format - warm cast (more red/yellow)
        card[:, :267] = [160, 175, 190]  # Platinum with warm cast
        card[:, 267:534] = [210, 230, 245]  # Off-white
        card[:, 534:] = [220, 240, 255]  # White

        # Run pipeline - sample_card returns (CardSamples, debug_image)
        samples, _ = sample_card(card)
        orientation = detect_orientation(samples)
        correction_input = build_correction_input(samples, orientation)
        params = compute_correction_from_input(correction_input)

        # Should detect correct orientation (darkest on left)
        assert orientation.flipped_180 is False

        # Should compute white balance to correct warm cast
        # B channel needs most boost, R needs least
        r_factor, g_factor, b_factor = params.white_balance_factors
        assert b_factor > r_factor  # Blue needs more boost to counter warm cast


# =============================================================================
# 2-Point vs 3-Point Tone Curve Tests
# =============================================================================


class TestToneCurvePointSelection:
    """Tests for the 2-point/3-point tone curve logic."""

    def test_3_point_curve_when_brightness_order_correct(self):
        """When W > OW > Pt, use 3-point curve."""
        samples = CardSamples(
            left=PositionalSample(position="left", rgb=(180, 180, 180)),  # Platinum
            middle=PositionalSample(position="middle", rgb=(240, 240, 240)),  # Off-white
            right=PositionalSample(position="right", rgb=(250, 250, 250)),  # White
            gradient=GradientInfo(slope=0.0, confidence=1.0),
        )
        orientation = detect_orientation(samples)
        correction_input = build_correction_input(samples, orientation)

        # Should have 3 tone points
        assert len(correction_input.tone_points) == 3
        assert correction_input.ambiguous_brightness is False

        # Check sources
        sources = {p.source for p in correction_input.tone_points}
        assert sources == {"platinum", "off_white", "white"}

    def test_2_point_curve_when_white_darker_than_off_white(self):
        """When W <= OW (ambiguous), use 2-point curve."""
        # White measures darker than off-white due to lighting
        samples = CardSamples(
            left=PositionalSample(position="left", rgb=(180, 180, 180)),  # Platinum
            middle=PositionalSample(position="middle", rgb=(245, 245, 245)),  # Off-white (brighter!)
            right=PositionalSample(position="right", rgb=(240, 240, 240)),  # White (darker due to shadow)
            gradient=GradientInfo(slope=0.0, confidence=1.0),
        )
        orientation = detect_orientation(samples)
        correction_input = build_correction_input(samples, orientation)

        # Should have 2 tone points only
        assert len(correction_input.tone_points) == 2
        assert correction_input.ambiguous_brightness is True

        # Check sources - off_white excluded
        sources = {p.source for p in correction_input.tone_points}
        assert sources == {"platinum", "white"}

    def test_2_point_curve_when_white_equals_off_white(self):
        """When W == OW (equal), use 2-point curve."""
        samples = CardSamples(
            left=PositionalSample(position="left", rgb=(180, 180, 180)),  # Platinum
            middle=PositionalSample(position="middle", rgb=(240, 240, 240)),  # Off-white
            right=PositionalSample(position="right", rgb=(240, 240, 240)),  # White (same as OW)
            gradient=GradientInfo(slope=0.0, confidence=1.0),
        )
        orientation = detect_orientation(samples)
        correction_input = build_correction_input(samples, orientation)

        assert len(correction_input.tone_points) == 2
        assert correction_input.ambiguous_brightness is True

    def test_raises_error_when_off_white_darker_than_platinum(self):
        """When OW <= Pt, raise CalibrationError (invalid)."""
        # Off-white measures darker than platinum - something is very wrong
        samples = CardSamples(
            left=PositionalSample(position="left", rgb=(200, 200, 200)),  # "Platinum" but bright
            middle=PositionalSample(position="middle", rgb=(180, 180, 180)),  # "Off-white" but darker!
            right=PositionalSample(position="right", rgb=(250, 250, 250)),  # White
            gradient=GradientInfo(slope=0.0, confidence=1.0),
        )
        # This should detect left as platinum (darkest edge)... wait, middle is darkest
        # So orientation detection should fail first
        with pytest.raises(CalibrationError):
            orientation = detect_orientation(samples)

    def test_raises_error_when_off_white_darker_than_platinum_after_normalization(self):
        """When OW <= Pt after gradient normalization, raise CalibrationError."""
        # Scenario: Raw samples have right as darkest (orientation succeeds as flipped)
        # But after gradient normalization, off_white becomes darker than platinum
        #
        # Raw: right(170) < middle(200) < left(250)
        # Orientation: flipped (right is platinum)
        #
        # With gradient slope = -0.15:
        # - left (pos 0): center_x = 133, offset = -0.15 * (133-400) = 40
        # - middle (pos 1): center_x = 400, offset = 0
        # - right (pos 2): center_x = 667, offset = -0.15 * (667-400) = -40
        #
        # Normalized:
        # - platinum (right): 170 - (-40) = 210
        # - off_white (middle): 200 - 0 = 200
        # - white (left): 250 - 40 = 210
        #
        # Now off_white(200) < platinum(210)! Should raise error.
        samples = CardSamples(
            left=PositionalSample(position="left", rgb=(250, 250, 250)),  # White
            middle=PositionalSample(position="middle", rgb=(200, 200, 200)),  # Off-white
            right=PositionalSample(position="right", rgb=(170, 170, 170)),  # Platinum (darkest edge)
            gradient=GradientInfo(slope=-0.15, confidence=1.0),
        )
        orientation = detect_orientation(samples)
        assert orientation.flipped_180 is True
        assert orientation.platinum_position == "right"

        # After gradient normalization, off_white will be darker than platinum
        with pytest.raises(CalibrationError) as exc_info:
            build_correction_input(samples, orientation)

        # Check the error message or details
        error_str = str(exc_info.value).lower()
        details_str = (exc_info.value.details or "").lower() if hasattr(exc_info.value, "details") else ""
        assert "brightness" in error_str or "off-white" in details_str or "platinum" in details_str

    def test_ambiguous_brightness_warning_in_correction_params(self):
        """When 2-point fallback used, add warning to CorrectionParams."""
        samples = CardSamples(
            left=PositionalSample(position="left", rgb=(180, 180, 180)),  # Platinum
            middle=PositionalSample(position="middle", rgb=(245, 245, 245)),  # Off-white (brighter!)
            right=PositionalSample(position="right", rgb=(240, 240, 240)),  # White (darker)
            gradient=GradientInfo(slope=0.0, confidence=1.0),
        )
        orientation = detect_orientation(samples)
        correction_input = build_correction_input(samples, orientation)
        params = compute_correction_from_input(correction_input)

        assert "ambiguous_brightness" in params.warnings

    def test_tone_curve_monotonic_in_both_modes(self):
        """Verify tone curve is monotonic in both 2-point and 3-point modes."""
        # 3-point case
        samples_3pt = CardSamples(
            left=PositionalSample(position="left", rgb=(180, 180, 180)),
            middle=PositionalSample(position="middle", rgb=(240, 240, 240)),
            right=PositionalSample(position="right", rgb=(250, 250, 250)),
            gradient=GradientInfo(slope=0.0, confidence=1.0),
        )
        orient_3pt = detect_orientation(samples_3pt)
        input_3pt = build_correction_input(samples_3pt, orient_3pt)

        # Verify monotonicity
        for i in range(len(input_3pt.tone_points) - 1):
            assert input_3pt.tone_points[i].measured <= input_3pt.tone_points[i + 1].measured
            assert input_3pt.tone_points[i].target <= input_3pt.tone_points[i + 1].target

        # 2-point case
        samples_2pt = CardSamples(
            left=PositionalSample(position="left", rgb=(180, 180, 180)),
            middle=PositionalSample(position="middle", rgb=(245, 245, 245)),
            right=PositionalSample(position="right", rgb=(240, 240, 240)),
            gradient=GradientInfo(slope=0.0, confidence=1.0),
        )
        orient_2pt = detect_orientation(samples_2pt)
        input_2pt = build_correction_input(samples_2pt, orient_2pt)

        # Verify monotonicity
        for i in range(len(input_2pt.tone_points) - 1):
            assert input_2pt.tone_points[i].measured <= input_2pt.tone_points[i + 1].measured
            assert input_2pt.tone_points[i].target <= input_2pt.tone_points[i + 1].target
