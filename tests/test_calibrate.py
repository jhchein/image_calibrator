"""Unit tests for calibration pipeline."""

from unittest.mock import patch

import numpy as np

from image_calibrator.calibrate import calibrate
from image_calibrator.errors import CalibrationError
from image_calibrator.models import (
    CardSamples,
    CorrectionInput,
    CorrectionParams,
    DetectionResult,
    GradientInfo,
    OrientationResult,
    PatchMeasurement,
    PositionalSample,
    ToneCurvePoint,
)


class TestCalibrateOrientationCorrection:
    """Tests for orientation correction in calibration pipeline."""

    @patch("image_calibrator.calibrate.apply_correction")
    @patch("image_calibrator.calibrate.compute_correction")
    @patch("image_calibrator.calibrate.build_correction_input")
    @patch("image_calibrator.calibrate.build_patch_diagnostics")
    @patch("image_calibrator.calibrate.detect_orientation")
    @patch("image_calibrator.calibrate.sample_card")
    @patch("image_calibrator.calibrate.extract_card")
    @patch("image_calibrator.calibrate.detect_card_with_rotation")
    def test_calibrate_correct_orientation(
        self,
        mock_detect,
        mock_extract,
        mock_sample,
        mock_orient,
        mock_diagnostics,
        mock_build_input,
        mock_compute,
        mock_apply,
    ):
        """Calibration succeeds when card is upright (ascending brightness)."""
        # Setup
        image = np.zeros((480, 640, 3), dtype=np.uint8)

        # Mock detection
        detection = DetectionResult(
            success=True,
            card_corners=[(10, 20), (100, 25), (95, 80), (12, 78)],
            confidence=0.95,
        )
        mock_detect.return_value = (detection, image)

        # Mock extraction and sampling
        card_image = np.zeros((566, 800, 3), dtype=np.uint8)
        mock_extract.return_value = card_image

        # Mock card samples (ascending brightness: correct orientation)
        samples = CardSamples(
            left=PositionalSample(position="left", rgb=(165, 165, 165)),
            middle=PositionalSample(position="middle", rgb=(230, 230, 230)),
            right=PositionalSample(position="right", rgb=(245, 245, 245)),
            gradient=GradientInfo(slope=0.0, confidence=1.0),
        )
        mock_sample.return_value = (samples, None)

        # Mock orientation detection (correct orientation)
        orientation = OrientationResult(
            flipped_180=False,
            confidence=0.9,
            platinum_position="left",
            brightness_order=["left", "middle", "right"],
        )
        mock_orient.return_value = orientation

        # Mock correction input
        correction_input = CorrectionInput(
            white_rgb=(245, 245, 245),
            tone_points=[
                ToneCurvePoint(
                    measured=165,
                    target=179,
                    measured_rgb=(165, 165, 165),
                    target_rgb=(179, 179, 179),
                    source="platinum",
                ),
                ToneCurvePoint(
                    measured=230,
                    target=242,
                    measured_rgb=(230, 230, 230),
                    target_rgb=(242, 242, 242),
                    source="off_white",
                ),
                ToneCurvePoint(
                    measured=245,
                    target=255,
                    measured_rgb=(245, 245, 245),
                    target_rgb=(255, 255, 255),
                    source="white",
                ),
            ],
            orientation=orientation,
        )
        mock_build_input.return_value = correction_input

        # Mock patch diagnostics
        patches = [
            PatchMeasurement(
                name="platinum",
                card_position="left",
                expected_rgb=(179, 179, 179),
                measured_rgb=(165, 165, 165),
                bbox=(0, 0, 100, 100),
            ),
            PatchMeasurement(
                name="off_white",
                card_position="middle",
                expected_rgb=(242, 242, 242),
                measured_rgb=(230, 230, 230),
                bbox=(100, 0, 100, 100),
            ),
            PatchMeasurement(
                name="white",
                card_position="right",
                expected_rgb=(255, 255, 255),
                measured_rgb=(245, 245, 245),
                bbox=(200, 0, 100, 100),
            ),
        ]
        mock_diagnostics.return_value = patches

        # Mock correction
        correction = CorrectionParams(
            white_balance_factors=(1.0, 1.0, 1.0),
            tone_curve=[(0, 0), (255, 255)],
        )
        mock_compute.return_value = correction
        mock_apply.return_value = image

        # Execute
        result = calibrate(image)

        # Verify
        assert result.success is True
        assert result.normalized_image is not None
        assert len(result.patches) == 3
        assert result.patches[0].name == "platinum"
        assert result.patches[2].name == "white"

    @patch("image_calibrator.calibrate.apply_correction")
    @patch("image_calibrator.calibrate.compute_correction")
    @patch("image_calibrator.calibrate.build_correction_input")
    @patch("image_calibrator.calibrate.build_patch_diagnostics")
    @patch("image_calibrator.calibrate.detect_orientation")
    @patch("image_calibrator.calibrate.sample_card")
    @patch("image_calibrator.calibrate.extract_card")
    @patch("image_calibrator.calibrate.detect_card_with_rotation")
    def test_calibrate_with_180_flip(
        self,
        mock_detect,
        mock_extract,
        mock_sample,
        mock_orient,
        mock_diagnostics,
        mock_build_input,
        mock_compute,
        mock_apply,
    ):
        """Calibration succeeds when card is upside-down (descending brightness)."""
        # Setup
        image = np.zeros((480, 640, 3), dtype=np.uint8)

        # Mock detection
        detection = DetectionResult(
            success=True,
            card_corners=[(10, 20), (100, 25), (95, 80), (12, 78)],
            confidence=0.95,
        )
        mock_detect.return_value = (detection, image)

        # Mock extraction
        card_image = np.zeros((566, 800, 3), dtype=np.uint8)
        mock_extract.return_value = card_image

        # Mock card samples (descending brightness: flipped orientation)
        samples = CardSamples(
            left=PositionalSample(position="left", rgb=(245, 245, 245)),
            middle=PositionalSample(position="middle", rgb=(230, 230, 230)),
            right=PositionalSample(position="right", rgb=(165, 165, 165)),
            gradient=GradientInfo(slope=0.0, confidence=1.0),
        )
        mock_sample.return_value = (samples, None)

        # Mock orientation detection (flipped)
        orientation = OrientationResult(
            flipped_180=True,
            confidence=0.9,
            platinum_position="right",
            brightness_order=["right", "middle", "left"],
        )
        mock_orient.return_value = orientation

        # Mock correction input
        correction_input = CorrectionInput(
            white_rgb=(245, 245, 245),
            tone_points=[
                ToneCurvePoint(
                    measured=165,
                    target=179,
                    measured_rgb=(165, 165, 165),
                    target_rgb=(179, 179, 179),
                    source="platinum",
                ),
                ToneCurvePoint(
                    measured=230,
                    target=242,
                    measured_rgb=(230, 230, 230),
                    target_rgb=(242, 242, 242),
                    source="off_white",
                ),
                ToneCurvePoint(
                    measured=245,
                    target=255,
                    measured_rgb=(245, 245, 245),
                    target_rgb=(255, 255, 255),
                    source="white",
                ),
            ],
            orientation=orientation,
        )
        mock_build_input.return_value = correction_input

        # Mock patch diagnostics (labels correctly assigned despite flip)
        patches = [
            PatchMeasurement(
                name="platinum",
                card_position="right",
                expected_rgb=(179, 179, 179),
                measured_rgb=(165, 165, 165),
                bbox=(200, 0, 100, 100),
            ),
            PatchMeasurement(
                name="off_white",
                card_position="middle",
                expected_rgb=(242, 242, 242),
                measured_rgb=(230, 230, 230),
                bbox=(100, 0, 100, 100),
            ),
            PatchMeasurement(
                name="white",
                card_position="left",
                expected_rgb=(255, 255, 255),
                measured_rgb=(245, 245, 245),
                bbox=(0, 0, 100, 100),
            ),
        ]
        mock_diagnostics.return_value = patches

        # Mock correction
        correction = CorrectionParams(
            white_balance_factors=(1.0, 1.0, 1.0),
            tone_curve=[(0, 0), (255, 255)],
        )
        mock_compute.return_value = correction
        mock_apply.return_value = image

        # Execute
        result = calibrate(image)

        # Verify
        assert result.success is True
        assert result.normalized_image is not None
        # Patches should be correctly labeled despite flipped card
        assert len(result.patches) == 3
        assert result.patches[0].name == "platinum"
        assert result.patches[2].name == "white"

    @patch("image_calibrator.calibrate.detect_orientation")
    @patch("image_calibrator.calibrate.sample_card")
    @patch("image_calibrator.calibrate.extract_card")
    @patch("image_calibrator.calibrate.detect_card_with_rotation")
    def test_calibrate_ambiguous_orientation_raises_error(self, mock_detect, mock_extract, mock_sample, mock_orient):
        """Calibration fails when patch brightness is ambiguous."""
        # Setup
        image = np.zeros((480, 640, 3), dtype=np.uint8)

        # Mock detection
        detection = DetectionResult(
            success=True,
            card_corners=[(10, 20), (100, 25), (95, 80), (12, 78)],
            confidence=0.95,
        )
        mock_detect.return_value = (detection, image)

        # Mock extraction
        card_image = np.zeros((566, 800, 3), dtype=np.uint8)
        mock_extract.return_value = card_image

        # Mock card samples (middle is darkest: ambiguous)
        samples = CardSamples(
            left=PositionalSample(position="left", rgb=(220, 220, 220)),
            middle=PositionalSample(position="middle", rgb=(180, 180, 180)),  # darkest
            right=PositionalSample(position="right", rgb=(221, 221, 221)),
            gradient=GradientInfo(slope=0.0, confidence=1.0),
        )
        mock_sample.return_value = (samples, None)

        # Mock orientation detection raises CalibrationError
        mock_orient.side_effect = CalibrationError(
            message="Card orientation ambiguous",
            details="Middle patch is darkest, which is unexpected.",
        )

        # Execute and verify
        result = calibrate(image)
        assert result.success is False
        assert result.error == "calibration_error"
        assert "middle patch is darkest" in result.details.lower()
