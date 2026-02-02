"""Unit tests for calibrate module."""

import numpy as np
import pytest
from pathlib import Path

from image_calibrator.calibrate import calibrate, calibrate_file
from image_calibrator.models import CalibrationResult


class TestCalibrate:
    """Tests for calibrate function."""

    def test_returns_calibration_result(self):
        """Returns CalibrationResult on any input."""
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        result = calibrate(image)

        assert isinstance(result, CalibrationResult)
        assert hasattr(result, "success")
        assert hasattr(result, "detection")
        assert hasattr(result, "patches")
        assert hasattr(result, "correction")

    def test_fails_on_blank_image(self):
        """Fails gracefully on image with no markers."""
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        result = calibrate(image)

        assert result.success is False
        assert result.error == "card_not_found"
        assert result.detection is not None
        assert result.detection.success is False

    def test_result_serializable(self):
        """Result can be serialized to dict."""
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        result = calibrate(image)

        result_dict = result.to_dict()

        assert isinstance(result_dict, dict)
        assert "success" in result_dict
        assert "error" in result_dict


class TestCalibrateFile:
    """Tests for calibrate_file function."""

    def test_file_not_found(self, tmp_path):
        """Raises FileNotFoundError for missing file."""
        fake_path = tmp_path / "nonexistent.jpg"

        with pytest.raises(FileNotFoundError):
            calibrate_file(fake_path)
