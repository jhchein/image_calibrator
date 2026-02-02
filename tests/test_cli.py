"""Tests for CLI module."""

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from image_calibrator.cli.main import (
    _get_debug_path,
    _get_output_path,
    main,
)
from image_calibrator.models import CalibrationResult, CardDetection


class TestOutputPath:
    """Tests for _get_output_path."""

    def test_explicit_output(self, tmp_path: Path) -> None:
        """Explicit --output is used directly."""
        input_path = tmp_path / "photo.jpg"
        output_arg = tmp_path / "result.png"
        assert _get_output_path(input_path, output_arg) == output_arg

    def test_default_adds_calibrated_suffix(self, tmp_path: Path) -> None:
        """Default output adds _calibrated to stem."""
        input_path = tmp_path / "photo.jpg"
        result = _get_output_path(input_path, None)
        assert result == tmp_path / "photo_calibrated.jpg"

    def test_default_preserves_extension(self, tmp_path: Path) -> None:
        """Default output preserves original extension."""
        input_path = tmp_path / "image.png"
        result = _get_output_path(input_path, None)
        assert result.suffix == ".png"

    def test_no_extension_defaults_to_jpg(self, tmp_path: Path) -> None:
        """Files without extension default to .jpg."""
        input_path = tmp_path / "image"
        result = _get_output_path(input_path, None)
        assert result.suffix == ".jpg"


class TestDebugPath:
    """Tests for _get_debug_path."""

    def test_adds_debug_suffix(self, tmp_path: Path) -> None:
        """Debug path adds _debug to stem."""
        output_path = tmp_path / "photo_calibrated.jpg"
        result = _get_debug_path(output_path)
        assert result == tmp_path / "photo_calibrated_debug.jpg"


class TestMainCLI:
    """Integration tests for main() entry point."""

    def test_missing_input_returns_2(self, tmp_path: Path, monkeypatch) -> None:
        """Missing input file returns exit code 2."""
        missing = tmp_path / "nonexistent.jpg"
        monkeypatch.setattr(sys, "argv", ["image-calibrator", str(missing)])

        exit_code = main()
        assert exit_code == 2

    def test_successful_calibration_returns_0(self, tmp_path: Path, monkeypatch) -> None:
        """Successful calibration returns exit code 0."""
        # Create test input
        input_path = tmp_path / "test.jpg"
        input_path.touch()

        # Mock the calibration pipeline
        mock_result = CalibrationResult(
            success=True,
            normalized_image=np.zeros((100, 100, 3), dtype=np.uint8),
            detection=CardDetection(success=True, confidence=1.0),
        )

        with patch("image_calibrator.cli.main.calibrate_file", return_value=mock_result):
            with patch("image_calibrator.cli.main.save_result", return_value=True):
                monkeypatch.setattr(sys, "argv", ["image-calibrator", str(input_path)])
                exit_code = main()

        assert exit_code == 0

    def test_failed_detection_returns_1(self, tmp_path: Path, monkeypatch) -> None:
        """Failed card detection returns exit code 1."""
        input_path = tmp_path / "test.jpg"
        input_path.touch()

        mock_result = CalibrationResult(
            success=False,
            error="card_not_found",
            details="No ArUco markers detected",
        )

        with patch("image_calibrator.cli.main.calibrate_file", return_value=mock_result):
            monkeypatch.setattr(sys, "argv", ["image-calibrator", str(input_path)])
            exit_code = main()

        assert exit_code == 1

    def test_json_output_writes_to_stdout(
        self, tmp_path: Path, monkeypatch, capsys
    ) -> None:
        """--json flag outputs CalibrationResult as JSON."""
        input_path = tmp_path / "test.jpg"
        input_path.touch()

        mock_result = CalibrationResult(
            success=True,
            normalized_image=np.zeros((100, 100, 3), dtype=np.uint8),
            detection=CardDetection(success=True, confidence=0.75),
        )

        with patch("image_calibrator.cli.main.calibrate_file", return_value=mock_result):
            with patch("image_calibrator.cli.main.save_result", return_value=True):
                monkeypatch.setattr(
                    sys, "argv", ["image-calibrator", str(input_path), "--json"]
                )
                main()

        captured = capsys.readouterr()
        result_dict = json.loads(captured.out)

        assert result_dict["success"] is True
        assert result_dict["detection"]["confidence"] == 0.75

    def test_debug_flag_saves_overlay(self, tmp_path: Path, monkeypatch) -> None:
        """--debug flag saves debug visualization."""
        input_path = tmp_path / "test.jpg"
        input_path.touch()

        mock_result = CalibrationResult(
            success=True,
            normalized_image=np.zeros((100, 100, 3), dtype=np.uint8),
            detection=CardDetection(success=True, confidence=1.0),
        )

        mock_image = np.zeros((100, 100, 3), dtype=np.uint8)

        with patch("image_calibrator.cli.main.calibrate_file", return_value=mock_result):
            with patch("image_calibrator.cli.main.save_result", return_value=True):
                with patch("cv2.imread", return_value=mock_image):
                    with patch("cv2.imwrite", return_value=True) as mock_write:
                        monkeypatch.setattr(
                            sys, "argv", ["image-calibrator", str(input_path), "--debug"]
                        )
                        main()

        # Check debug image was written
        calls = mock_write.call_args_list
        debug_calls = [c for c in calls if "_debug" in str(c[0][0])]
        assert len(debug_calls) == 1


class TestDebugOverlay:
    """Tests for debug overlay drawing."""

    def test_draw_debug_overlay_returns_copy(self) -> None:
        """draw_debug_overlay returns a copy, not modifying original."""
        from image_calibrator.cli.debug import draw_debug_overlay

        image = np.zeros((100, 100, 3), dtype=np.uint8)
        result = CalibrationResult(success=False, error="test")

        debug = draw_debug_overlay(image, result)

        # Should return different array
        assert debug is not image

        # Original should be unchanged
        assert np.all(image == 0)
