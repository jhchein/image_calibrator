"""ArUco-based card detection module.

Detects calibration card using ArUco markers and extracts patch measurements.
"""

import logging
from typing import Optional

import cv2
import numpy as np
from numpy.typing import NDArray

from .errors import CalibrationError, CardNotFoundError
from .models import (
    CardDetection,
    MarkerDetection,
    PatchMeasurement,
    REFERENCE_PATCHES,
)

logger = logging.getLogger(__name__)

# ============================================================================
# Configuration Constants
# ============================================================================

# ArUco marker configuration
ARUCO_DICT = cv2.aruco.DICT_4X4_50
MARKER_IDS = {0: "top-left", 1: "top-right", 2: "bottom-left", 3: "bottom-right"}

# Canonical card dimensions (A4 aspect ratio)
CANONICAL_WIDTH = 800
CANONICAL_HEIGHT = 1131

# Minimum markers required for detection
MIN_MARKERS = 3

# Patch sampling configuration
PATCH_SAMPLE_SIZE = 40  # pixels, radius of sample region


# ============================================================================
# Patch Positions
# ============================================================================

# Patch positions as (x_fraction, y_fraction) of canonical card (800 x 1131)
# Measured from actual extracted card image (2026-02-02):
#
# Neutral row: patch width ~115px, spacing ~135px, y ~429px
# Color row: patch width ~165px, spacing ~185px, y ~653px
#
PATCH_POSITIONS: dict[str, tuple[float, float]] = {
    # Neutral row: first center at x=131.5px, spacing=135px, y=429px
    "black": (0.164, 0.379),
    "dark_gray": (0.333, 0.379),
    "mid_gray": (0.502, 0.379),
    "light_gray": (0.671, 0.379),
    "white": (0.839, 0.379),
    # Color row: first center at x=123px, spacing=185px, y=653px
    "warm": (0.154, 0.577),
    "cool": (0.385, 0.577),
    "tan": (0.616, 0.577),
    "slate": (0.847, 0.577),
}


# ============================================================================
# Detection Functions
# ============================================================================


def detect_card(image: NDArray[np.uint8]) -> CardDetection:
    """Detect ArUco markers and compute card quadrilateral.

    Args:
        image: Input image (BGR, uint8)

    Returns:
        CardDetection with markers, card_quad, and confidence
    """
    # Initialize ArUco detector
    aruco_dict = cv2.aruco.getPredefinedDictionary(ARUCO_DICT)
    parameters = cv2.aruco.DetectorParameters()
    detector = cv2.aruco.ArucoDetector(aruco_dict, parameters)

    # Detect markers
    corners, ids, rejected = detector.detectMarkers(image)

    if ids is None or len(ids) == 0:
        logger.debug("No ArUco markers detected")
        return CardDetection(
            success=False,
            markers=[],
            confidence=0.0,
            error="No ArUco markers detected",
        )

    # Build marker detections
    markers: list[MarkerDetection] = []
    detected_ids: set[int] = set()

    for i, marker_id in enumerate(ids.flatten()):
        if marker_id in MARKER_IDS:
            markers.append(
                MarkerDetection(
                    marker_id=int(marker_id),
                    corners=corners[i][0].astype(np.float32),
                )
            )
            detected_ids.add(int(marker_id))

    logger.debug(f"Detected {len(markers)} valid markers: {sorted(detected_ids)}")

    # Check minimum markers
    if len(markers) < MIN_MARKERS:
        return CardDetection(
            success=False,
            markers=markers,
            confidence=len(markers) / 4.0,
            error=f"Only {len(markers)} markers detected, need at least {MIN_MARKERS}",
        )

    # Compute card quad from marker corners
    card_quad = _compute_card_quad(markers, detected_ids)

    if card_quad is None:
        return CardDetection(
            success=False,
            markers=markers,
            confidence=len(markers) / 4.0,
            error="Failed to compute card quadrilateral",
        )

    return CardDetection(
        success=True,
        markers=markers,
        card_quad=card_quad,
        confidence=len(markers) / 4.0,
    )


def _compute_card_quad(
    markers: list[MarkerDetection],
    detected_ids: set[int],
) -> Optional[NDArray[np.float32]]:
    """Compute card quadrilateral from marker corners.

    Uses the outer corner of each marker to define the card boundary.
    If only 3 markers detected, infers the 4th using parallelogram geometry.

    Args:
        markers: List of detected markers
        detected_ids: Set of detected marker IDs

    Returns:
        4×2 array of card corners [TL, TR, BL, BR], or None if failed
    """
    # Map marker ID to its outer corner
    # Each marker has 4 corners [TL, TR, BR, BL] in marker space
    # We want the corner that faces outward from the card
    outer_corner_index = {
        0: 0,  # top-left marker → use its top-left corner
        1: 1,  # top-right marker → use its top-right corner
        2: 3,  # bottom-left marker → use its bottom-left corner
        3: 2,  # bottom-right marker → use its bottom-right corner
    }

    # Extract outer corners for detected markers
    corners: dict[int, NDArray[np.float32]] = {}
    for marker in markers:
        idx = outer_corner_index[marker.marker_id]
        corners[marker.marker_id] = marker.corners[idx]

    # If only 3 markers, infer the 4th
    if len(corners) == 3:
        missing_id = (set(MARKER_IDS.keys()) - detected_ids).pop()
        corners[missing_id] = _infer_missing_corner(corners, missing_id)
        logger.info(f"Inferred missing marker {missing_id} using parallelogram")

    # Build quad in order [TL, TR, BL, BR]
    try:
        card_quad = np.array(
            [corners[0], corners[1], corners[2], corners[3]],
            dtype=np.float32,
        )
        return card_quad
    except KeyError as e:
        logger.error(f"Missing corner for marker: {e}")
        return None


def _infer_missing_corner(
    corners: dict[int, NDArray[np.float32]],
    missing_id: int,
) -> NDArray[np.float32]:
    """Infer missing corner using parallelogram geometry.

    For a parallelogram, opposite corners sum to the same value:
    TL + BR = TR + BL

    Args:
        corners: Dict of existing corners {marker_id: (x, y)}
        missing_id: ID of missing marker (0-3)

    Returns:
        Inferred corner position
    """
    # Parallelogram inference:
    # corner[missing] = adjacent_1 + adjacent_2 - diagonal
    if missing_id == 0:  # TL missing
        return corners[1] + corners[2] - corners[3]
    elif missing_id == 1:  # TR missing
        return corners[0] + corners[3] - corners[2]
    elif missing_id == 2:  # BL missing
        return corners[0] + corners[3] - corners[1]
    else:  # BR missing (id=3)
        return corners[1] + corners[2] - corners[0]


# ============================================================================
# Card Extraction
# ============================================================================


def extract_card(
    image: NDArray[np.uint8],
    card_quad: NDArray[np.float32],
) -> NDArray[np.uint8]:
    """Perspective-transform card region to canonical dimensions.

    Args:
        image: Source image (BGR, uint8)
        card_quad: 4×2 array of card corners [TL, TR, BL, BR]

    Returns:
        Transformed card image (CANONICAL_WIDTH × CANONICAL_HEIGHT, BGR, uint8)

    Raises:
        CalibrationError: If transformation fails
    """
    # Define destination points
    dst_points = np.array(
        [
            [0, 0],  # TL
            [CANONICAL_WIDTH, 0],  # TR
            [0, CANONICAL_HEIGHT],  # BL
            [CANONICAL_WIDTH, CANONICAL_HEIGHT],  # BR
        ],
        dtype=np.float32,
    )

    # Compute perspective transform
    try:
        matrix = cv2.getPerspectiveTransform(card_quad, dst_points)
        card_image = cv2.warpPerspective(
            image,
            matrix,
            (CANONICAL_WIDTH, CANONICAL_HEIGHT),
        )
        return card_image
    except cv2.error as e:
        raise CalibrationError(
            message="Perspective transform failed",
            details=str(e),
        )


# ============================================================================
# Patch Sampling
# ============================================================================


def sample_patches(
    card_image: NDArray[np.uint8],
) -> list[PatchMeasurement]:
    """Sample all patches from canonical card image.

    Args:
        card_image: Perspective-corrected card (CANONICAL_WIDTH × CANONICAL_HEIGHT, BGR)

    Returns:
        List of PatchMeasurement for each patch
    """
    measurements: list[PatchMeasurement] = []

    for name, (x_frac, y_frac) in PATCH_POSITIONS.items():
        # Convert fraction to pixel coordinates
        cx = int(x_frac * CANONICAL_WIDTH)
        cy = int(y_frac * CANONICAL_HEIGHT)

        # Define sample region
        half_size = PATCH_SAMPLE_SIZE // 2
        x1 = max(0, cx - half_size)
        x2 = min(CANONICAL_WIDTH, cx + half_size)
        y1 = max(0, cy - half_size)
        y2 = min(CANONICAL_HEIGHT, cy + half_size)

        # Extract region and compute mean
        region = card_image[y1:y2, x1:x2]
        mean_bgr = region.mean(axis=(0, 1))

        # Convert BGR → RGB
        measured_rgb = (int(mean_bgr[2]), int(mean_bgr[1]), int(mean_bgr[0]))

        # Get expected value
        expected_rgb = REFERENCE_PATCHES.get(name, (128, 128, 128))

        measurements.append(
            PatchMeasurement(
                name=name,
                expected_rgb=expected_rgb,
                measured_rgb=measured_rgb,
                bbox=(x1, y1, x2 - x1, y2 - y1),
            )
        )

        logger.debug(f"Patch {name}: measured={measured_rgb}, expected={expected_rgb}")

    return measurements


# ============================================================================
# Convenience Functions
# ============================================================================


def detect_and_extract(
    image: NDArray[np.uint8],
) -> tuple[CardDetection, Optional[NDArray[np.uint8]]]:
    """Detect card and extract to canonical dimensions.

    Convenience function combining detect_card() and extract_card().

    Args:
        image: Input image (BGR, uint8)

    Returns:
        (CardDetection, card_image or None)

    Raises:
        CardNotFoundError: If detection fails
    """
    detection = detect_card(image)

    if not detection.success or detection.card_quad is None:
        raise CardNotFoundError(
            message="Card detection failed",
            details=detection.error,
        )

    card_image = extract_card(image, detection.card_quad)
    return detection, card_image
