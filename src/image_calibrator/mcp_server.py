"""MCP server for image calibration.

Exposes the calibrate_image tool for use by AI agents and LLMs.

Usage:
    # Local (stdio transport)
    image-calibrator-mcp

    # HTTP transport (for Azure Functions)
    image-calibrator-mcp --http
"""

import base64
import json
import logging
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from .calibrate import calibrate
from .cli.debug import draw_debug_overlay

logger = logging.getLogger(__name__)

# Image size limits (in bytes)
WARN_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB

LOCAL_SMOKE_TEST_URL = "http://localhost:7071/mcp"
LOCAL_SMOKE_TEST_TIMEOUT = 2
LOCAL_SMOKE_TEST_MAX_ATTEMPTS = 10
LOCAL_SMOKE_TEST_DELAY_SECONDS = 0.5


def _decode_base64_image(data: str) -> np.ndarray:
    """Decode base64 string to OpenCV image (BGR).

    Args:
        data: Base64-encoded image data

    Returns:
        OpenCV image array (BGR, uint8)

    Raises:
        ValueError: If decoding fails
    """
    try:
        # Remove data URL prefix if present
        if "," in data:
            data = data.split(",", 1)[1]

        image_bytes = base64.b64decode(data)
        nparr = np.frombuffer(image_bytes, np.uint8)
        image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        if image is None:
            raise ValueError("Failed to decode image data")

        return image
    except Exception as e:
        raise ValueError(f"Invalid base64 image data: {e}") from e


def _encode_image_base64(image: np.ndarray, format: str = ".jpg") -> str:
    """Encode OpenCV image to base64 string.

    Args:
        image: OpenCV image array (BGR, uint8)
        format: Image format extension (.jpg, .png)

    Returns:
        Base64-encoded image string
    """
    if format == ".jpg":
        params = [cv2.IMWRITE_JPEG_QUALITY, 95]
    else:
        params = [cv2.IMWRITE_PNG_COMPRESSION, 9]

    success, encoded = cv2.imencode(format, image, params)
    if not success:
        raise ValueError(f"Failed to encode image as {format}")

    return base64.b64encode(encoded.tobytes()).decode("utf-8")


def _check_image_size(data: str) -> tuple[bool, str | None]:
    """Check image size and return (ok, warning).

    Args:
        data: Base64-encoded image data

    Returns:
        Tuple of (is_acceptable, warning_message)
    """
    # Estimate decoded size (base64 is ~4/3 of original)
    estimated_size = len(data) * 3 // 4

    if estimated_size > MAX_SIZE_BYTES:
        return False, f"Image too large ({estimated_size / 1024 / 1024:.1f} MB). Maximum is 10 MB."

    if estimated_size > WARN_SIZE_BYTES:
        return (
            True,
            f"Large image ({estimated_size / 1024 / 1024:.1f} MB). Consider using smaller images for faster processing.",
        )

    return True, None


def _calibrate_from_base64(
    image_base64: str,
    save_debug: bool = False,
) -> dict:
    """Calibrate image from base64 data.

    Args:
        image_base64: Base64-encoded image
        save_debug: Include debug visualization

    Returns:
        Result dictionary
    """
    # Check size
    ok, size_warning = _check_image_size(image_base64)
    if not ok:
        return {
            "success": False,
            "error": "image_too_large",
            "details": size_warning,
        }

    # Decode image
    try:
        image = _decode_base64_image(image_base64)
    except ValueError as e:
        return {
            "success": False,
            "error": "invalid_image",
            "details": str(e),
        }

    # Run calibration
    result = calibrate(image)

    # Build response
    response = result.to_dict()

    # Add size warning if applicable
    if size_warning:
        warnings = response.get("correction", {}).get("warnings", [])
        if isinstance(warnings, list):
            warnings.append(size_warning)

    # Encode calibrated image
    if result.success and result.normalized_image is not None:
        response["calibrated_image_base64"] = _encode_image_base64(result.normalized_image, ".jpg")

    # Encode debug image if requested
    if save_debug:
        debug_image = draw_debug_overlay(image, result)
        response["debug_image_base64"] = _encode_image_base64(debug_image, ".jpg")

    return response


def _calibrate_from_path(
    image_path: str,
    save_debug: bool = False,
) -> dict:
    """Calibrate image from file path.

    Args:
        image_path: Path to image file
        save_debug: Include debug visualization

    Returns:
        Result dictionary
    """
    path = Path(image_path)

    if not path.exists():
        return {
            "success": False,
            "error": "file_not_found",
            "details": f"Image not found: {image_path}",
        }

    # Check file size
    file_size = path.stat().st_size
    if file_size > MAX_SIZE_BYTES:
        return {
            "success": False,
            "error": "image_too_large",
            "details": f"Image too large ({file_size / 1024 / 1024:.1f} MB). Maximum is 10 MB.",
        }

    size_warning = None
    if file_size > WARN_SIZE_BYTES:
        size_warning = f"Large image ({file_size / 1024 / 1024:.1f} MB). Consider using smaller images."

    # Load image
    image = cv2.imread(str(path))
    if image is None:
        return {
            "success": False,
            "error": "invalid_image",
            "details": f"Could not read image: {image_path}",
        }

    # Run calibration
    result = calibrate(image)

    # Build response
    response = result.to_dict()

    # Add size warning
    if size_warning:
        warnings = response.get("correction", {}).get("warnings", [])
        if isinstance(warnings, list):
            warnings.append(size_warning)

    # Encode calibrated image
    if result.success and result.normalized_image is not None:
        response["calibrated_image_base64"] = _encode_image_base64(result.normalized_image, ".jpg")

    # Encode debug image if requested
    if save_debug:
        debug_image = draw_debug_overlay(image, result)
        response["debug_image_base64"] = _encode_image_base64(debug_image, ".jpg")

    return response


# MCP Server setup - import only when needed to avoid dependency issues
def _create_mcp_server():
    """Create and configure MCP server with tools."""
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP(
        name="image-calibrator",
        instructions="Normalize images using a reference color card for consistent color evaluation. "
        "The image must contain a visible calibration card with ArUco markers.",
        stateless_http=True,
        json_response=True,
    )

    @mcp.tool()
    def calibrate_image(
        image_base64: str | None = None,
        image_path: str | None = None,
        save_debug: bool = False,
    ) -> dict:
        """Normalize an image using a reference color card.

        The image must contain a visible calibration card with ArUco markers
        and color patches. The tool detects the card, samples the color patches,
        and applies correction to normalize the image colors.

        Args:
            image_base64: Base64-encoded image data (JPEG or PNG).
                Preferred for cloud/remote usage.
            image_path: Absolute path to image file.
                Only works in local mode with filesystem access.
            save_debug: If True, include a debug visualization showing
                detected markers and card outline.

        Returns:
            Dictionary containing:
            - success: Whether calibration succeeded
            - calibrated_image_base64: Corrected image as base64 (on success)
            - debug_image_base64: Debug overlay as base64 (if save_debug=True)
            - detection: Card detection details
            - patches: Color patch measurements
            - correction: Applied correction parameters
            - error: Error code (on failure)
            - details: Error description (on failure)
        """
        # Priority: base64 > path
        if image_base64:
            return _calibrate_from_base64(image_base64, save_debug)
        elif image_path:
            return _calibrate_from_path(image_path, save_debug)
        else:
            return {
                "success": False,
                "error": "no_input",
                "details": "Either image_base64 or image_path must be provided",
            }

    return mcp


def _should_run_local_smoke_test() -> bool:
    return (
        os.getenv("AZURE_FUNCTIONS_ENVIRONMENT") == "Development"
        and os.getenv("MCP_LOCAL_SMOKE_TEST") == "1"
    )


def _run_local_smoke_test() -> None:
    url = os.getenv("MCP_LOCAL_SMOKE_TEST_URL", LOCAL_SMOKE_TEST_URL)
    payload = {"jsonrpc": "2.0", "method": "tools/list", "id": 1}
    data = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    for attempt in range(1, LOCAL_SMOKE_TEST_MAX_ATTEMPTS + 1):
        try:
            request = urllib.request.Request(url, data=data, headers=headers, method="POST")
            with urllib.request.urlopen(request, timeout=LOCAL_SMOKE_TEST_TIMEOUT) as response:
                body = response.read().decode("utf-8")

            result = json.loads(body)
            tools = result.get("result", {}).get("tools", [])
            if any(tool.get("name") == "calibrate_image" for tool in tools):
                logger.info("Local MCP smoke test passed.")
                return

            logger.warning("Local MCP smoke test failed: calibrate_image missing.")
            return
        except Exception as exc:
            if attempt >= LOCAL_SMOKE_TEST_MAX_ATTEMPTS:
                logger.warning(
                    "Local MCP smoke test failed after %d attempts: %s",
                    LOCAL_SMOKE_TEST_MAX_ATTEMPTS,
                    exc,
                )
                return

            time.sleep(LOCAL_SMOKE_TEST_DELAY_SECONDS)


def main():
    """MCP server entry point."""
    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(message)s",
        stream=sys.stderr,
    )

    # Create server
    mcp = _create_mcp_server()

    # Select transport based on args
    if "--http" in sys.argv:
        logger.info("Starting MCP server with streamable-http transport...")
        if _should_run_local_smoke_test():
            logger.info("Local MCP smoke test enabled.")
            thread = threading.Thread(target=_run_local_smoke_test, daemon=True)
            thread.start()
        mcp.run(transport="streamable-http")
    else:
        # Default: stdio for local usage
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
