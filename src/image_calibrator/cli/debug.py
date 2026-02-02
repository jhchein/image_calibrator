"""Debug visualization for calibration results.

Draws detection overlays on the original image to help diagnose
card detection and patch sampling.
"""

import cv2
import numpy as np
from numpy.typing import NDArray

from ..models import CalibrationResult, CardDetection, PatchMeasurement

# Colors (BGR)
COLOR_SUCCESS = (0, 200, 0)  # Green
COLOR_FAIL = (0, 0, 200)  # Red
COLOR_MARKER = (255, 165, 0)  # Orange
COLOR_PATCH = (255, 255, 0)  # Cyan
COLOR_TEXT = (255, 255, 255)  # White


def draw_debug_overlay(
    image: NDArray[np.uint8],
    result: CalibrationResult,
) -> NDArray[np.uint8]:
    """Draw debug overlay on image showing detection results.

    Args:
        image: Original input image (BGR, uint8)
        result: Calibration result with detection info

    Returns:
        Copy of image with debug overlays drawn
    """
    debug = image.copy()

    if result.detection is not None:
        _draw_detection(debug, result.detection)

    # Draw status text
    status = "SUCCESS" if result.success else f"FAILED: {result.error}"
    color = COLOR_SUCCESS if result.success else COLOR_FAIL
    _draw_text(debug, status, (10, 30), color)

    if result.detection:
        conf_text = f"Confidence: {result.detection.confidence:.0%}"
        _draw_text(debug, conf_text, (10, 60), COLOR_TEXT)

    if result.correction and result.correction.warnings:
        for i, warning in enumerate(result.correction.warnings):
            _draw_text(debug, f"⚠ {warning}", (10, 90 + i * 25), COLOR_FAIL)

    return debug


def _draw_detection(image: NDArray[np.uint8], detection: CardDetection) -> None:
    """Draw detected markers and card quadrilateral."""
    # Draw markers
    for marker in detection.markers:
        corners = marker.corners.astype(np.int32)
        cv2.polylines(image, [corners], True, COLOR_MARKER, 2)

        # Label with marker ID
        center = corners.mean(axis=0).astype(int)
        cv2.putText(
            image,
            str(marker.marker_id),
            tuple(center),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            COLOR_MARKER,
            2,
        )

    # Draw card quad
    if detection.card_quad is not None:
        quad = detection.card_quad.astype(np.int32)
        cv2.polylines(image, [quad], True, COLOR_SUCCESS, 3)


def _draw_text(
    image: NDArray[np.uint8],
    text: str,
    position: tuple[int, int],
    color: tuple[int, int, int],
) -> None:
    """Draw text with background for readability."""
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = 0.7
    thickness = 2

    (w, h), baseline = cv2.getTextSize(text, font, scale, thickness)
    x, y = position

    # Draw background
    cv2.rectangle(image, (x - 2, y - h - 2), (x + w + 2, y + baseline + 2), (0, 0, 0), -1)

    # Draw text
    cv2.putText(image, text, (x, y), font, scale, color, thickness)
