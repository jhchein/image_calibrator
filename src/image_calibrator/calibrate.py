"""Main calibration pipeline orchestration.

Combines detection and correction into a single calibration workflow.
"""

import logging
from pathlib import Path
from typing import Union

import cv2
import numpy as np
from numpy.typing import NDArray

from image_calibrator.correction import apply_correction, compute_correction
from image_calibrator.detection import (
    build_correction_input,
    build_patch_diagnostics,
    detect_card_with_rotation,
    detect_orientation,
    extract_card,
    sample_card,
)
from image_calibrator.errors import AmbiguousDetectionError, CalibrationError, CardNotFoundError
from image_calibrator.models import CalibrationResult

logger = logging.getLogger(__name__)


def calibrate(
    image: NDArray[np.uint8],
    debug: bool = False,
) -> CalibrationResult:
    """Full calibration pipeline with automatic orientation handling.

    Uses the clean API with explicit data flow:
    1. Detect card and extract region
    2. Sample card positions (no identity assumptions)
    3. Detect orientation (darkest = Platinum)
    4. Build correction input (sorted, monotonic tone curve)
    5. Compute and apply correction

    Args:
        image: Input image as BGR numpy array
        debug: If True, include debug information in result

    Returns:
        CalibrationResult with normalized image or error information
    """
    try:
        # Step 1: Detect card (tries portrait orientation if landscape fails)
        logger.info("Detecting reference card...")
        detection, image_for_extraction = detect_card_with_rotation(image, debug=debug)

        if not detection.success:
            raise CardNotFoundError(details=detection.error or "Card detection failed")

        logger.info(f"Card detected with confidence {detection.confidence:.3f}")

        # Step 2: Extract perspective-corrected card
        card_image = extract_card(image_for_extraction, detection.card_corners)

        # Step 3: Sample card positions with gradient analysis
        samples, _ = sample_card(card_image, debug=debug)

        logger.debug(
            f"Samples: left={samples.left.brightness:.1f}, "
            f"middle={samples.middle.brightness:.1f}, "
            f"right={samples.right.brightness:.1f}"
        )
        logger.debug(f"Gradient: slope={samples.gradient.slope:.4f}, confidence={samples.gradient.confidence:.2f}")

        # Step 4: Detect orientation from brightness order
        orientation = detect_orientation(samples)

        logger.info(
            f"Orientation: {'flipped 180°' if orientation.flipped_180 else 'correct'} "
            f"(Platinum on {orientation.platinum_position})"
        )

        # Step 5: Build correction input (sorted, monotonic)
        correction_input = build_correction_input(samples, orientation)

        logger.debug(
            "Tone points (sorted): "
            + ", ".join(f"{p.source}={p.measured}→{p.target}" for p in correction_input.tone_points)
        )

        # Step 6: Build patch diagnostics for reporting
        patches = build_patch_diagnostics(samples, orientation)

        for patch in patches:
            logger.debug(
                f"  {patch.name} ({patch.card_position}): measured={patch.measured_rgb}, expected={patch.expected_rgb}"
            )

        # Step 7: Compute correction parameters
        logger.info("Computing correction parameters...")
        correction = compute_correction(correction_input)

        if correction.warnings:
            logger.warning(f"Correction warnings: {correction.warnings}")
        if correction.color_cast:
            logger.info(f"Detected color cast: {correction.color_cast}")

        # Step 8: Apply correction to original image
        logger.info("Applying correction...")
        normalized = apply_correction(image, correction)

        logger.info("Calibration complete")

        return CalibrationResult(
            success=True,
            normalized_image=normalized,
            detection=detection,
            patches=patches,
            correction=correction,
        )

    except CardNotFoundError as e:
        logger.error(f"Card not found: {e.message}")
        return CalibrationResult(
            success=False,
            error="card_not_found",
            details=e.details,
        )

    except AmbiguousDetectionError as e:
        logger.error(f"Ambiguous detection: {e.message}")
        return CalibrationResult(
            success=False,
            error="ambiguous_detection",
            details=e.details,
        )

    except CalibrationError as e:
        logger.error(f"Calibration error: {e.message}")
        return CalibrationResult(
            success=False,
            error="calibration_error",
            details=e.details,
        )

    except Exception as e:
        logger.exception(f"Unexpected error during calibration: {e}")
        return CalibrationResult(
            success=False,
            error="unexpected_error",
            details=str(e),
        )


def calibrate_file(
    path: Union[str, Path],
    debug: bool = False,
) -> CalibrationResult:
    """Load image from file and calibrate.

    Args:
        path: Path to image file
        debug: If True, include debug information in result

    Returns:
        CalibrationResult with normalized image or error information
    """
    path = Path(path)

    if not path.exists():
        return CalibrationResult(
            success=False,
            error="file_not_found",
            details=f"File not found: {path}",
        )

    # Load image
    logger.info(f"Loading image: {path}")
    image = cv2.imread(str(path))

    if image is None:
        return CalibrationResult(
            success=False,
            error="invalid_image",
            details=f"Could not read image: {path}",
        )

    logger.debug(f"Image loaded: {image.shape[1]}x{image.shape[0]}")

    return calibrate(image, debug=debug)
