"""Calibration pipeline orchestration.

Combines detection and correction into a single calibration workflow.
"""

import logging
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

from .correction import apply_correction, compute_correction
from .detection import detect_card, extract_card, sample_patches
from .errors import CalibrationError, CardNotFoundError
from .models import CalibrationResult

logger = logging.getLogger(__name__)


def calibrate(image: NDArray[np.uint8]) -> CalibrationResult:
    """Full calibration pipeline: detect → sample → correct.

    Args:
        image: Input image (BGR, uint8)

    Returns:
        CalibrationResult with corrected image and diagnostics
    """
    # Step 1: Detect card
    logger.info("Detecting calibration card...")
    detection = detect_card(image)

    if not detection.success or detection.card_quad is None:
        logger.warning(f"Card detection failed: {detection.error}")
        return CalibrationResult(
            success=False,
            detection=detection,
            error="card_not_found",
            details=detection.error,
        )

    logger.info(f"Card detected with confidence {detection.confidence:.0%}")

    # Step 2: Extract card
    try:
        card_image = extract_card(image, detection.card_quad)
    except CalibrationError as e:
        logger.error(f"Card extraction failed: {e}")
        return CalibrationResult(
            success=False,
            detection=detection,
            error="extraction_failed",
            details=str(e),
        )

    # Step 3: Sample patches
    logger.info("Sampling patches...")
    patches = sample_patches(card_image)
    logger.info(f"Sampled {len(patches)} patches")

    # Step 4: Compute correction
    try:
        correction = compute_correction(patches)
    except ValueError as e:
        logger.error(f"Correction computation failed: {e}")
        return CalibrationResult(
            success=False,
            detection=detection,
            patches=patches,
            error="correction_failed",
            details=str(e),
        )

    if correction.warnings:
        logger.warning(f"Correction warnings: {correction.warnings}")

    # Step 5: Apply correction
    logger.info("Applying correction...")
    normalized_image = apply_correction(image, correction)

    logger.info("Calibration complete")
    return CalibrationResult(
        success=True,
        normalized_image=normalized_image,
        detection=detection,
        patches=patches,
        correction=correction,
    )


def calibrate_file(path: Path | str) -> CalibrationResult:
    """Calibrate image from file path.

    Args:
        path: Path to input image

    Returns:
        CalibrationResult with corrected image and diagnostics

    Raises:
        FileNotFoundError: If image file doesn't exist
        CalibrationError: If image cannot be loaded
    """
    path = Path(path)

    if not path.exists():
        raise FileNotFoundError(f"Image not found: {path}")

    image = cv2.imread(str(path))

    if image is None:
        raise CalibrationError(
            message="Failed to load image",
            details=f"Could not read: {path}",
        )

    return calibrate(image)


def save_result(
    result: CalibrationResult,
    output_path: Path | str,
    quality: int = 95,
) -> bool:
    """Save calibrated image to file.

    Args:
        result: Calibration result with normalized_image
        output_path: Path to save corrected image
        quality: JPEG quality (1-100)

    Returns:
        True if saved successfully, False otherwise
    """
    if not result.success or result.normalized_image is None:
        logger.error("Cannot save: calibration failed or no image")
        return False

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Determine format from extension
    ext = output_path.suffix.lower()
    if ext in {".jpg", ".jpeg"}:
        params = [cv2.IMWRITE_JPEG_QUALITY, quality]
    elif ext == ".png":
        params = [cv2.IMWRITE_PNG_COMPRESSION, 9]
    else:
        params = []

    success = cv2.imwrite(str(output_path), result.normalized_image, params)

    if success:
        logger.info(f"Saved calibrated image to {output_path}")
    else:
        logger.error(f"Failed to save image to {output_path}")

    return success
