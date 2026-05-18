"""Tests for MCP server module."""

import base64
from pathlib import Path

import cv2
import numpy as np
import pytest

from image_calibrator.mcp_server import (
    _calibrate_from_base64,
    _calibrate_from_path,
    _check_image_size,
    _decode_base64_image,
    _encode_image_base64,
    _should_run_local_smoke_test,
)


class TestDecodeBase64Image:
    """Tests for _decode_base64_image."""

    def test_decodes_valid_jpeg(self) -> None:
        """Decodes valid JPEG base64 data."""
        # Create a simple test image
        image = np.zeros((100, 100, 3), dtype=np.uint8)
        image[:, :] = [255, 0, 0]  # Blue in BGR

        # Encode to base64
        _, encoded = cv2.imencode(".jpg", image)
        b64_data = base64.b64encode(encoded.tobytes()).decode("utf-8")

        # Decode
        result = _decode_base64_image(b64_data)

        assert result.shape == (100, 100, 3)
        assert result.dtype == np.uint8

    def test_decodes_with_data_url_prefix(self) -> None:
        """Handles data URL prefix."""
        image = np.zeros((50, 50, 3), dtype=np.uint8)
        _, encoded = cv2.imencode(".png", image)
        b64_data = base64.b64encode(encoded.tobytes()).decode("utf-8")
        data_url = f"data:image/png;base64,{b64_data}"

        result = _decode_base64_image(data_url)

        assert result.shape == (50, 50, 3)

    def test_raises_on_invalid_data(self) -> None:
        """Raises ValueError on invalid data."""
        with pytest.raises(ValueError, match="Invalid base64"):
            _decode_base64_image("not-valid-base64!!!")


class TestEncodeImageBase64:
    """Tests for _encode_image_base64."""

    def test_encodes_to_jpeg(self) -> None:
        """Encodes image to JPEG base64."""
        image = np.zeros((100, 100, 3), dtype=np.uint8)

        result = _encode_image_base64(image, ".jpg")

        # Should be valid base64
        decoded = base64.b64decode(result)
        assert len(decoded) > 0

    def test_encodes_to_png(self) -> None:
        """Encodes image to PNG base64."""
        image = np.zeros((100, 100, 3), dtype=np.uint8)

        result = _encode_image_base64(image, ".png")

        decoded = base64.b64decode(result)
        # PNG magic bytes
        assert decoded[:4] == b"\x89PNG"


class TestCheckImageSize:
    """Tests for _check_image_size."""

    def test_small_image_ok(self) -> None:
        """Small images are accepted without warning."""
        # ~100 bytes of base64
        small_data = "a" * 100

        ok, warning = _check_image_size(small_data)

        assert ok is True
        assert warning is None

    def test_large_image_warns(self) -> None:
        """Large images get warning but are accepted."""
        # Create data that estimates to >5MB but <10MB
        # Base64 is ~4/3 of original, so 7MB base64 ≈ 5.25MB decoded
        large_data = "a" * (7 * 1024 * 1024)

        ok, warning = _check_image_size(large_data)

        assert ok is True
        assert warning is not None
        assert "Large image" in warning

    def test_huge_image_rejected(self) -> None:
        """Huge images are rejected."""
        # Create data that estimates to >10MB
        # 14MB base64 ≈ 10.5MB decoded
        huge_data = "a" * (14 * 1024 * 1024)

        ok, warning = _check_image_size(huge_data)

        assert ok is False
        assert "too large" in warning


class TestCalibrateFromBase64:
    """Tests for _calibrate_from_base64."""

    def test_returns_error_on_invalid_data(self) -> None:
        """Returns error dict on invalid base64."""
        result = _calibrate_from_base64("invalid-data!!!")

        assert result["success"] is False
        assert result["error"] == "invalid_image"

    def test_returns_error_on_huge_image(self) -> None:
        """Returns error on images exceeding size limit."""
        huge_data = "a" * (14 * 1024 * 1024)

        result = _calibrate_from_base64(huge_data)

        assert result["success"] is False
        assert result["error"] == "image_too_large"

    def test_processes_valid_image(self) -> None:
        """Processes valid image (detection may fail but no error)."""
        # Create a simple test image (no card, so detection will fail)
        image = np.zeros((200, 200, 3), dtype=np.uint8)
        _, encoded = cv2.imencode(".jpg", image)
        b64_data = base64.b64encode(encoded.tobytes()).decode("utf-8")

        result = _calibrate_from_base64(b64_data)

        # Should process without raising, but detection fails
        assert "success" in result
        # Detection fails on blank image, but that's expected
        if not result["success"]:
            assert result["error"] == "card_not_found"


class TestCalibrateFromPath:
    """Tests for _calibrate_from_path."""

    def test_returns_error_on_missing_file(self) -> None:
        """Returns error on missing file."""
        result = _calibrate_from_path("/nonexistent/path/image.jpg")

        assert result["success"] is False
        assert result["error"] == "file_not_found"

    def test_processes_valid_file(self, tmp_path: Path) -> None:
        """Processes valid image file."""
        # Create test image
        image = np.zeros((200, 200, 3), dtype=np.uint8)
        image_path = tmp_path / "test.jpg"
        cv2.imwrite(str(image_path), image)

        result = _calibrate_from_path(str(image_path))

        assert "success" in result
        # Detection fails on blank image, but path handling works
        if not result["success"]:
            assert result["error"] == "card_not_found"


class TestMCPServerCreation:
    """Tests for MCP server creation."""

    def test_server_creates_successfully(self) -> None:
        """MCP server can be created."""
        from image_calibrator.mcp_server import _create_mcp_server

        mcp = _create_mcp_server()

        assert mcp is not None
        assert mcp.name == "image-calibrator"


class TestLocalSmokeTestGating:
    """Tests for local smoke test gating logic."""

    def test_smoke_test_disabled_by_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Defaults to disabled when environment variables are unset."""
        monkeypatch.delenv("AZURE_FUNCTIONS_ENVIRONMENT", raising=False)
        monkeypatch.delenv("MCP_LOCAL_SMOKE_TEST", raising=False)

        assert _should_run_local_smoke_test() is False

    def test_smoke_test_enabled_for_local_dev(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Enabled only when both local dev gates are set."""
        monkeypatch.setenv("AZURE_FUNCTIONS_ENVIRONMENT", "Development")
        monkeypatch.setenv("MCP_LOCAL_SMOKE_TEST", "1")

        assert _should_run_local_smoke_test() is True
