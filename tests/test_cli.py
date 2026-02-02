"""Tests for CLI module."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np

from image_calibrator.cli.main import (
    _discover_images,
    _get_batch_output_path,
    _get_debug_path,
    _get_output_path,
    _is_skippable,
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

    def test_json_output_writes_to_stdout(self, tmp_path: Path, monkeypatch, capsys) -> None:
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
                monkeypatch.setattr(sys, "argv", ["image-calibrator", str(input_path), "--json"])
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
                        monkeypatch.setattr(sys, "argv", ["image-calibrator", str(input_path), "--debug"])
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


class TestIsSkippable:
    """Tests for _is_skippable."""

    def test_calibrated_suffix_skipped(self) -> None:
        """Files ending with _calibrated are skipped."""
        assert _is_skippable(Path("photo_calibrated.jpg")) is True

    def test_debug_suffix_skipped(self) -> None:
        """Files ending with _debug are skipped."""
        assert _is_skippable(Path("photo_debug.jpg")) is True

    def test_calibrated_debug_suffix_skipped(self) -> None:
        """Files ending with _calibrated_debug are skipped."""
        assert _is_skippable(Path("photo_calibrated_debug.jpg")) is True

    def test_regular_file_not_skipped(self) -> None:
        """Regular files are not skipped."""
        assert _is_skippable(Path("photo.jpg")) is False
        assert _is_skippable(Path("IMG_1234.JPG")) is False

    def test_case_insensitive(self) -> None:
        """Skip logic is case-insensitive."""
        assert _is_skippable(Path("photo_CALIBRATED.jpg")) is True
        assert _is_skippable(Path("photo_DEBUG.png")) is True


class TestDiscoverImages:
    """Tests for _discover_images."""

    def test_finds_jpg_files(self, tmp_path: Path) -> None:
        """Discovers .jpg files."""
        (tmp_path / "photo1.jpg").touch()
        (tmp_path / "photo2.JPG").touch()
        images = _discover_images(tmp_path)
        assert len(images) == 2

    def test_finds_png_files(self, tmp_path: Path) -> None:
        """Discovers .png files."""
        (tmp_path / "photo.png").touch()
        images = _discover_images(tmp_path)
        assert len(images) == 1

    def test_skips_calibrated_files(self, tmp_path: Path) -> None:
        """Skips files with _calibrated suffix."""
        (tmp_path / "photo.jpg").touch()
        (tmp_path / "photo_calibrated.jpg").touch()
        images = _discover_images(tmp_path)
        assert len(images) == 1
        assert images[0].name == "photo.jpg"

    def test_skips_debug_files(self, tmp_path: Path) -> None:
        """Skips files with _debug suffix."""
        (tmp_path / "photo.jpg").touch()
        (tmp_path / "photo_debug.jpg").touch()
        images = _discover_images(tmp_path)
        assert len(images) == 1

    def test_skips_non_image_files(self, tmp_path: Path) -> None:
        """Skips non-image files."""
        (tmp_path / "photo.jpg").touch()
        (tmp_path / "readme.txt").touch()
        (tmp_path / "data.json").touch()
        images = _discover_images(tmp_path)
        assert len(images) == 1

    def test_returns_sorted(self, tmp_path: Path) -> None:
        """Returns images sorted alphabetically."""
        (tmp_path / "c.jpg").touch()
        (tmp_path / "a.jpg").touch()
        (tmp_path / "b.jpg").touch()
        images = _discover_images(tmp_path)
        assert [p.name for p in images] == ["a.jpg", "b.jpg", "c.jpg"]


class TestBatchOutputPath:
    """Tests for _get_batch_output_path."""

    def test_same_dir_when_no_output_dir(self, tmp_path: Path) -> None:
        """Uses input directory when output_dir is None."""
        input_path = tmp_path / "photo.jpg"
        result = _get_batch_output_path(input_path, None)
        assert result == tmp_path / "photo_calibrated.jpg"

    def test_uses_output_dir(self, tmp_path: Path) -> None:
        """Uses specified output directory."""
        input_path = tmp_path / "input" / "photo.jpg"
        output_dir = tmp_path / "output"
        result = _get_batch_output_path(input_path, output_dir)
        assert result == output_dir / "photo_calibrated.jpg"


class TestBatchMode:
    """Integration tests for batch/directory mode."""

    def test_directory_mode_processes_images(self, tmp_path: Path, monkeypatch) -> None:
        """Directory input processes all images."""
        # Create test images
        (tmp_path / "photo1.jpg").touch()
        (tmp_path / "photo2.jpg").touch()

        mock_result = CalibrationResult(
            success=True,
            normalized_image=np.zeros((100, 100, 3), dtype=np.uint8),
            detection=CardDetection(success=True, confidence=1.0),
        )

        with patch("image_calibrator.cli.main.calibrate_file", return_value=mock_result):
            with patch("image_calibrator.cli.main.save_result", return_value=True):
                monkeypatch.setattr(sys, "argv", ["image-calibrator", str(tmp_path)])
                exit_code = main()

        assert exit_code == 0

    def test_directory_mode_skips_calibrated(self, tmp_path: Path, monkeypatch) -> None:
        """Directory mode skips _calibrated files."""
        (tmp_path / "photo.jpg").touch()
        (tmp_path / "photo_calibrated.jpg").touch()

        call_count = 0

        def mock_calibrate(path):
            nonlocal call_count
            call_count += 1
            return CalibrationResult(
                success=True,
                normalized_image=np.zeros((100, 100, 3), dtype=np.uint8),
            )

        with patch("image_calibrator.cli.main.calibrate_file", side_effect=mock_calibrate):
            with patch("image_calibrator.cli.main.save_result", return_value=True):
                monkeypatch.setattr(sys, "argv", ["image-calibrator", str(tmp_path)])
                main()

        # Only the original photo.jpg should be processed
        assert call_count == 1

    def test_output_flag_errors_with_directory(self, tmp_path: Path, monkeypatch) -> None:
        """--output (-o) errors when input is directory."""
        (tmp_path / "photo.jpg").touch()

        monkeypatch.setattr(
            sys, "argv",
            ["image-calibrator", str(tmp_path), "-o", str(tmp_path / "out.jpg")]
        )
        exit_code = main()

        assert exit_code == 2

    def test_output_dir_flag_errors_with_file(self, tmp_path: Path, monkeypatch) -> None:
        """--output-dir errors when input is file."""
        input_path = tmp_path / "photo.jpg"
        input_path.touch()

        monkeypatch.setattr(
            sys, "argv",
            ["image-calibrator", str(input_path), "--output-dir", str(tmp_path)]
        )
        exit_code = main()

        assert exit_code == 2

    def test_empty_directory_returns_2(self, tmp_path: Path, monkeypatch) -> None:
        """Empty directory returns exit code 2."""
        monkeypatch.setattr(sys, "argv", ["image-calibrator", str(tmp_path)])
        exit_code = main()

        assert exit_code == 2

    def test_partial_failure_returns_1(self, tmp_path: Path, monkeypatch) -> None:
        """If some images fail, returns exit code 1."""
        (tmp_path / "good.jpg").touch()
        (tmp_path / "bad.jpg").touch()

        def mock_calibrate(path):
            if "good" in str(path):
                return CalibrationResult(
                    success=True,
                    normalized_image=np.zeros((100, 100, 3), dtype=np.uint8),
                )
            return CalibrationResult(success=False, error="card_not_found")

        with patch("image_calibrator.cli.main.calibrate_file", side_effect=mock_calibrate):
            with patch("image_calibrator.cli.main.save_result", return_value=True):
                monkeypatch.setattr(sys, "argv", ["image-calibrator", str(tmp_path)])
                exit_code = main()

        assert exit_code == 1
