"""Unit tests for detection module."""

import numpy as np
import pytest

from image_calibrator.detection import assign_patch_labels, sample_patches


class TestSamplePatches:
    """Tests for sample_patches function."""

    def test_returns_three_measurements(self):
        """Sample patches returns exactly 3 RGB measurements."""
        # Create a simple card image with three distinct regions
        card_image = np.zeros((566, 800, 3), dtype=np.uint8)
        # LEFT: darker gray
        card_image[:, :267] = [100, 100, 100]
        # MIDDLE: medium gray
        card_image[:, 267:534] = [150, 150, 150]
        # RIGHT: lighter gray
        card_image[:, 534:] = [200, 200, 200]

        measurements, _ = sample_patches(card_image, debug=False)

        assert len(measurements) == 3
        assert all(isinstance(m, tuple) and len(m) == 3 for m in measurements)

    def test_converts_bgr_to_rgb(self):
        """Sample patches converts BGR to RGB correctly."""
        # Create card with blue region (BGR order)
        card_image = np.zeros((566, 800, 3), dtype=np.uint8)
        card_image[:, :] = [255, 0, 0]  # Blue in BGR

        measurements, _ = sample_patches(card_image, debug=False)

        # Should return RGB, so R=0, G=0, B=255
        for rgb in measurements:
            assert rgb[0] == 0  # Red
            assert rgb[1] == 0  # Green
            assert rgb[2] == 255  # Blue


class TestAssignPatchLabels:
    """Tests for assign_patch_labels function."""

    def test_ascending_brightness_correct_labels(self):
        """Ascending brightness assigns labels in normal order."""
        # Measurements with ascending brightness (correct orientation)
        measurements = [
            (165, 165, 165),  # Darker (Platinum)
            (230, 230, 230),  # Medium (Off-White)
            (245, 245, 245),  # Brighter (White)
        ]

        patches = assign_patch_labels(measurements)

        assert len(patches) == 3
        assert patches[0].name == "platinum"
        assert patches[1].name == "off_white"
        assert patches[2].name == "white"
        assert patches[0].measured_rgb == (165, 165, 165)
        assert patches[2].measured_rgb == (245, 245, 245)

    def test_descending_brightness_reversed_labels(self):
        """Descending brightness assigns labels in reversed order."""
        # Measurements with descending brightness (flipped 180°)
        measurements = [
            (245, 245, 245),  # Brighter (actually White, not Platinum)
            (230, 230, 230),  # Medium (Off-White)
            (165, 165, 165),  # Darker (actually Platinum, not White)
        ]

        patches = assign_patch_labels(measurements)

        # Labels should be reversed, but returned in canonical order
        assert len(patches) == 3
        assert patches[0].name == "platinum"
        assert patches[1].name == "off_white"
        assert patches[2].name == "white"
        # But measurements should match their physical positions
        assert patches[0].measured_rgb == (165, 165, 165)  # Platinum at position 2
        assert patches[2].measured_rgb == (245, 245, 245)  # White at position 0

    def test_ambiguous_brightness_warns_for_non_monotonic(self):
        """Non-monotonic brightness proceeds with warning (darkest=Platinum logic)."""
        # Measurements that are neither ascending nor descending
        # But the new logic uses "darkest = Platinum" regardless of order
        measurements = [
            (220, 220, 220),  # Medium - this is darkest!
            (222, 222, 222),  # Slightly brighter
            (221, 221, 221),  # In between
        ]

        # Should succeed because darkest is position 0 (left)
        patches = assign_patch_labels(measurements)

        # Darkest becomes Platinum
        assert patches[0].name == "platinum"
        assert patches[0].measured_rgb == (220, 220, 220)

    def test_similar_brightness_warns_but_proceeds(self):
        """Very similar brightness values warn but proceed with best guess."""
        # All patches nearly identical (overexposed)
        measurements = [
            (250, 250, 250),
            (251, 251, 251),
            (249, 249, 249),  # This is darkest
        ]

        # Should warn but not raise - darkest (249) becomes Platinum
        patches = assign_patch_labels(measurements)

        assert len(patches) == 3
        # Position 2 (249) is darkest, so treated as Platinum
        assert patches[0].name == "platinum"
        assert patches[0].measured_rgb == (249, 249, 249)

    def test_wrong_measurement_count_raises_error(self):
        """Raises ValueError if not exactly 3 measurements."""
        measurements = [
            (165, 165, 165),
            (230, 230, 230),
        ]

        with pytest.raises(ValueError, match="Expected 3 measurements, got 2"):
            assign_patch_labels(measurements)
