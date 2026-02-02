"""Unit tests for detection module."""

import numpy as np
import pytest

from image_calibrator.detection import (
    CANONICAL_HEIGHT,
    CANONICAL_WIDTH,
    PATCH_POSITIONS,
    _compute_card_quad,
    _infer_missing_corner,
    detect_card,
    extract_card,
    sample_patches,
)
from image_calibrator.models import MarkerDetection


class TestDetectCard:
    """Tests for detect_card function."""

    def test_no_markers_returns_failure(self):
        """Detection fails on blank image."""
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        result = detect_card(image)

        assert result.success is False
        assert len(result.markers) == 0
        assert result.confidence == 0.0
        assert result.error is not None

    def test_returns_card_detection(self):
        """Result has correct structure."""
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        result = detect_card(image)

        assert hasattr(result, "success")
        assert hasattr(result, "markers")
        assert hasattr(result, "card_quad")
        assert hasattr(result, "confidence")


class TestInferMissingCorner:
    """Tests for 3-marker fallback geometry."""

    def test_infer_missing_top_left(self):
        """Can infer top-left from other 3 corners."""
        corners = {
            1: np.array([100, 0]),    # TR
            2: np.array([0, 100]),    # BL
            3: np.array([100, 100]),  # BR
        }
        result = _infer_missing_corner(corners, 0)
        expected = np.array([0, 0])  # TL
        np.testing.assert_array_almost_equal(result, expected)

    def test_infer_missing_bottom_right(self):
        """Can infer bottom-right from other 3 corners."""
        corners = {
            0: np.array([0, 0]),      # TL
            1: np.array([100, 0]),    # TR
            2: np.array([0, 100]),    # BL
        }
        result = _infer_missing_corner(corners, 3)
        expected = np.array([100, 100])  # BR
        np.testing.assert_array_almost_equal(result, expected)


class TestExtractCard:
    """Tests for extract_card function."""

    def test_output_dimensions(self):
        """Extracted card has canonical dimensions."""
        image = np.random.randint(0, 256, (480, 640, 3), dtype=np.uint8)
        card_quad = np.array([
            [100, 50],   # TL
            [540, 50],   # TR
            [100, 430],  # BL
            [540, 430],  # BR
        ], dtype=np.float32)

        result = extract_card(image, card_quad)

        assert result.shape == (CANONICAL_HEIGHT, CANONICAL_WIDTH, 3)
        assert result.dtype == np.uint8


class TestSamplePatches:
    """Tests for sample_patches function."""

    def test_returns_all_patches(self):
        """Samples all 9 patches."""
        card_image = np.full(
            (CANONICAL_HEIGHT, CANONICAL_WIDTH, 3),
            128,
            dtype=np.uint8,
        )

        patches = sample_patches(card_image)

        assert len(patches) == 9
        patch_names = {p.name for p in patches}
        expected_names = set(PATCH_POSITIONS.keys())
        assert patch_names == expected_names

    def test_measures_correct_rgb(self):
        """RGB values are measured correctly (BGR→RGB conversion)."""
        # Create card with known color
        card_image = np.zeros(
            (CANONICAL_HEIGHT, CANONICAL_WIDTH, 3),
            dtype=np.uint8,
        )
        # Set BGR values
        card_image[:, :, 0] = 50   # B
        card_image[:, :, 1] = 100  # G
        card_image[:, :, 2] = 150  # R

        patches = sample_patches(card_image)

        # All patches should measure (150, 100, 50) in RGB
        for patch in patches:
            assert patch.measured_rgb == (150, 100, 50)

    def test_patches_have_expected_values(self):
        """Each patch has correct expected_rgb from REFERENCE_PATCHES."""
        card_image = np.full(
            (CANONICAL_HEIGHT, CANONICAL_WIDTH, 3),
            128,
            dtype=np.uint8,
        )

        patches = sample_patches(card_image)

        # Check a few known patches
        patch_dict = {p.name: p for p in patches}

        assert patch_dict["black"].expected_rgb == (30, 30, 30)
        assert patch_dict["white"].expected_rgb == (255, 255, 255)
        assert patch_dict["mid_gray"].expected_rgb == (128, 128, 128)

    def test_patches_have_valid_bbox(self):
        """Each patch has valid bounding box."""
        card_image = np.full(
            (CANONICAL_HEIGHT, CANONICAL_WIDTH, 3),
            128,
            dtype=np.uint8,
        )

        patches = sample_patches(card_image)

        for patch in patches:
            x, y, w, h = patch.bbox
            assert x >= 0
            assert y >= 0
            assert w > 0
            assert h > 0
            assert x + w <= CANONICAL_WIDTH
            assert y + h <= CANONICAL_HEIGHT
