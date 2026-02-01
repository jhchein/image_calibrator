"""Card detection module for image calibration.

Detects a reference color card in an image using contour detection
and perspective correction.
"""

import logging
from typing import Optional

import cv2
import numpy as np
from numpy.typing import NDArray

from image_calibrator.errors import AmbiguousDetectionError, CardNotFoundError
from image_calibrator.models import (
    REFERENCE_PATCHES,
    CardSamples,
    CorrectionInput,
    DetectionResult,
    GradientInfo,
    OrientationResult,
    PatchMeasurement,
    PatchSamples,
    PositionalSample,
    ToneCurvePoint,
)

logger = logging.getLogger(__name__)

# ============================================================================
# Configuration Constants (from detection.instructions.md)
# ============================================================================

CARD_ASPECT_RATIO = 1.414  # DIN A4 landscape
ASPECT_RATIO_TOLERANCE = 0.2  # Allow 1.214–1.614 range for perspective
MIN_CARD_AREA_RATIO = 0.01  # Card at least 1% of image area
MAX_CARD_AREA_RATIO = 0.3  # Card at most 30% of image area
CANONICAL_CARD_WIDTH = 800  # Output width after perspective correction
CANONICAL_CARD_HEIGHT = 566  # Output height (800 / 1.414)
PATCH_MARGIN = 0.15  # Sample center 70% of each patch region

# Derived constants
MIN_ASPECT_RATIO = CARD_ASPECT_RATIO - ASPECT_RATIO_TOLERANCE  # 1.214
MAX_ASPECT_RATIO = CARD_ASPECT_RATIO + ASPECT_RATIO_TOLERANCE  # 1.614


# ============================================================================
# Detection Functions
# ============================================================================


def detect_card(
    image: NDArray[np.uint8],
    debug: bool = False,
) -> DetectionResult:
    """Detect reference card in image and return corners.

    Uses multiple detection strategies:
    1. Brightness-based segmentation (for light/white cards)
    2. Edge detection with improved preprocessing

    Args:
        image: Input image as BGR numpy array
        debug: If True, include intermediate images in result

    Returns:
        DetectionResult with card corners or error information
    """
    debug_images = {} if debug else None

    # Get image dimensions
    height, width = image.shape[:2]
    image_area = height * width
    min_area = image_area * MIN_CARD_AREA_RATIO
    max_area = image_area * MAX_CARD_AREA_RATIO

    logger.debug(f"Image size: {width}x{height}, area range: {min_area:.0f}-{max_area:.0f}")

    # Step 1: Convert to grayscale and LAB color space
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    l_channel = lab[:, :, 0]  # Lightness channel

    # Step 2: Multi-strategy edge detection
    # Strategy A: Brightness-based segmentation (for white/light cards)
    # Threshold to find bright regions
    _, bright_mask = cv2.threshold(l_channel, 200, 255, cv2.THRESH_BINARY)

    # Clean up the mask
    kernel = np.ones((5, 5), np.uint8)
    bright_mask = cv2.morphologyEx(bright_mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    bright_mask = cv2.morphologyEx(bright_mask, cv2.MORPH_OPEN, kernel, iterations=1)

    # Strategy B: Improved edge detection
    # Use bilateral filter to preserve edges while reducing noise
    filtered = cv2.bilateralFilter(gray, 9, 75, 75)
    edges_canny = cv2.Canny(filtered, 30, 100)

    # Dilate to close gaps
    kernel_small = np.ones((3, 3), np.uint8)
    edges_canny = cv2.dilate(edges_canny, kernel_small, iterations=2)

    # Combine strategies: use edges from bright regions + canny edges
    edges = cv2.bitwise_or(cv2.Canny(bright_mask, 50, 150), edges_canny)

    if debug_images is not None:
        debug_images["gray"] = gray
        debug_images["bright_mask"] = bright_mask
        debug_images["edges"] = edges

    # Step 3: Find contours from combined edges
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    logger.debug(f"Found {len(contours)} contours from edges")

    # Also find contours from brightness mask as fallback
    contours_bright, _ = cv2.findContours(bright_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    logger.debug(f"Found {len(contours_bright)} contours from brightness")

    # Combine both sets of contours
    all_contours = list(contours) + list(contours_bright)
    logger.debug(f"Found {len(contours)} contours from edges")

    # Also find contours from brightness mask as fallback
    contours_bright, _ = cv2.findContours(bright_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    logger.debug(f"Found {len(contours_bright)} contours from brightness")

    # Combine both sets of contours
    all_contours = list(contours) + list(contours_bright)
    logger.debug(f"Total {len(all_contours)} contours to evaluate")

    # Step 4: Filter and score candidates
    candidates = []

    for i, contour in enumerate(all_contours):
        # Approximate polygon
        epsilon = 0.02 * cv2.arcLength(contour, True)
        approx = cv2.approxPolyDP(contour, epsilon, True)

        # Must have 4 corners
        if len(approx) != 4:
            continue

        # Must be convex
        if not cv2.isContourConvex(approx):
            continue

        # Check area
        area = cv2.contourArea(approx)
        if area < min_area or area > max_area:
            continue

        # Get bounding rect for aspect ratio
        rect = cv2.minAreaRect(approx)
        box_width, box_height = rect[1]
        if box_width == 0 or box_height == 0:
            continue

        # Ensure width > height (landscape)
        if box_width < box_height:
            box_width, box_height = box_height, box_width

        aspect_ratio = box_width / box_height

        # Check aspect ratio
        if aspect_ratio < MIN_ASPECT_RATIO or aspect_ratio > MAX_ASPECT_RATIO:
            continue

        # Additional validation: check if region is light-colored (for white/beige cards)
        # Create mask for this contour
        mask = np.zeros(l_channel.shape, dtype=np.uint8)
        cv2.fillPoly(mask, [approx], 255)

        # Sample mean brightness in the region
        mean_brightness = cv2.mean(l_channel, mask=mask)[0]
        brightness_score = mean_brightness / 255.0  # Normalize to 0-1

        # For a white/light card, we expect high brightness (>180/255 = 0.7)
        # Give bonus if region is bright, penalty if dark
        if brightness_score < 0.5:  # Skip very dark regions
            logger.debug(f"Candidate {i}: Skipped (too dark: {brightness_score:.2f})")
            continue

        # Check uniformity: light cards should have low variance in brightness
        mean_val, std_val = cv2.meanStdDev(l_channel, mask=mask)
        uniformity_score = 1.0 - min(std_val[0][0] / 50.0, 1.0)  # Penalize high variance

        # Score candidate
        # - Prefer aspect ratio closer to 1.414
        # - Prefer larger area
        # - Prefer bright regions (likely to be white/beige card)
        # - Prefer uniform brightness (not patterned fabric)
        aspect_score = 1.0 - abs(aspect_ratio - CARD_ASPECT_RATIO) / ASPECT_RATIO_TOLERANCE
        area_score = area / max_area  # Normalized by max allowed area

        score = 0.35 * aspect_score + 0.25 * area_score + 0.25 * brightness_score + 0.15 * uniformity_score

        corners = approx.reshape(4, 2).tolist()
        candidates.append(
            {
                "corners": corners,
                "area": area,
                "aspect_ratio": aspect_ratio,
                "brightness": mean_brightness,
                "uniformity": uniformity_score,
                "score": score,
            }
        )

        logger.debug(
            f"Candidate {i}: AR={aspect_ratio:.3f}, area={area:.0f}, brightness={mean_brightness:.1f}, score={score:.3f}"
        )

    if debug_images is not None:
        # Draw all candidates
        candidates_img = image.copy()
        for cand in candidates:
            pts = np.array(cand["corners"], dtype=np.int32)
            cv2.polylines(candidates_img, [pts], True, (0, 255, 0), 2)
        debug_images["candidates"] = candidates_img

    # Step 5: Select best candidate
    if not candidates:
        logger.warning("No card candidates found")
        return DetectionResult(
            success=False,
            error="card_not_found",
            debug_images=debug_images,
        )

    # Sort by score, descending
    candidates.sort(key=lambda x: x["score"], reverse=True)

    # Check for ambiguity (multiple high-scoring candidates)
    if len(candidates) > 1:
        score_diff = candidates[0]["score"] - candidates[1]["score"]
        if score_diff < 0.15:  # Increased threshold for more sophisticated scoring
            logger.warning(
                f"Ambiguous detection: top 2 scores are {candidates[0]['score']:.3f} and {candidates[1]['score']:.3f}"
            )
            # Don't fail on ambiguity - just pick the best one with a warning
            # return DetectionResult(
            #     success=False,
            #     error="ambiguous_detection",
            #     confidence=candidates[0]["score"],
            #     debug_images=debug_images,
            # )

    # TODO: Use size and angle to detect best candidate more robustly

    best = candidates[0]
    corners = order_corners(best["corners"])

    logger.info(f"Card detected: AR={best['aspect_ratio']:.3f}, score={best['score']:.3f}")

    if debug_images is not None:
        # Draw best candidate
        result_img = image.copy()
        pts = np.array(corners, dtype=np.int32)
        cv2.polylines(result_img, [pts], True, (0, 255, 0), 3)
        for i, pt in enumerate(corners):
            cv2.circle(result_img, tuple(pt), 10, (0, 0, 255), -1)
            cv2.putText(
                result_img,
                str(i),
                tuple(pt),
                cv2.FONT_HERSHEY_SIMPLEX,
                1,
                (255, 255, 255),
                2,
            )
        debug_images["result"] = result_img

    return DetectionResult(
        success=True,
        card_corners=corners,
        confidence=best["score"],
        debug_images=debug_images,
    )


def order_corners(corners: list[list[int]]) -> list[tuple[int, int]]:
    """Order corners as: top-left, top-right, bottom-right, bottom-left.

    Args:
        corners: List of 4 corner points [x, y]

    Returns:
        Ordered list of corner tuples
    """
    pts = np.array(corners, dtype=np.float32)

    # Sort by sum (x+y) to find TL and BR
    s = pts.sum(axis=1)
    tl_idx = np.argmin(s)
    br_idx = np.argmax(s)

    # Sort by diff (y-x) to find TR and BL
    d = np.diff(pts, axis=1).flatten()
    tr_idx = np.argmin(d)
    bl_idx = np.argmax(d)

    ordered = [
        tuple(pts[tl_idx].astype(int)),
        tuple(pts[tr_idx].astype(int)),
        tuple(pts[br_idx].astype(int)),
        tuple(pts[bl_idx].astype(int)),
    ]

    return ordered


def extract_card(
    image: NDArray[np.uint8],
    corners: list[tuple[int, int]],
) -> NDArray[np.uint8]:
    """Perspective-correct card region to canonical orientation.

    Args:
        image: Input image as BGR numpy array
        corners: Four corners in order [TL, TR, BR, BL]

    Returns:
        Perspective-corrected card image (800x566)
    """
    src_pts = np.array(corners, dtype=np.float32)
    dst_pts = np.array(
        [
            [0, 0],
            [CANONICAL_CARD_WIDTH - 1, 0],
            [CANONICAL_CARD_WIDTH - 1, CANONICAL_CARD_HEIGHT - 1],
            [0, CANONICAL_CARD_HEIGHT - 1],
        ],
        dtype=np.float32,
    )

    matrix = cv2.getPerspectiveTransform(src_pts, dst_pts)
    card = cv2.warpPerspective(image, matrix, (CANONICAL_CARD_WIDTH, CANONICAL_CARD_HEIGHT))

    return card


def sample_patches(
    card_image: NDArray[np.uint8],
    debug: bool = False,
) -> tuple[list[tuple[int, int, int]], Optional[NDArray[np.uint8]]]:
    """Sample RGB values from three fixed positions.

    The card is divided into three vertical thirds (LEFT, MIDDLE, RIGHT).
    Returns raw RGB measurements without semantic labels.

    Args:
        card_image: Perspective-corrected card image (800x566, BGR)
        debug: If True, return visualization image

    Returns:
        Tuple of (measurements, optional debug image)
        - measurements: [(r,g,b), (r,g,b), (r,g,b)] for positions 0, 1, 2
        - debug_image: Optional visualization of sampling regions
    """
    height, width = card_image.shape[:2]
    third_width = width // 3

    # Calculate sampling regions (center 70% of each patch)
    margin_x = int(third_width * PATCH_MARGIN)
    margin_y = int(height * PATCH_MARGIN)

    measurements = []
    debug_img = card_image.copy() if debug else None

    for idx in [0, 1, 2]:  # LEFT, MIDDLE, RIGHT
        # Calculate patch region
        x_start = idx * third_width + margin_x
        x_end = (idx + 1) * third_width - margin_x
        y_start = margin_y
        y_end = height - margin_y

        # Extract region and compute mean RGB
        region = card_image[y_start:y_end, x_start:x_end]
        # OpenCV uses BGR, convert to RGB for measurement
        mean_bgr = region.mean(axis=(0, 1))
        mean_rgb = (int(mean_bgr[2]), int(mean_bgr[1]), int(mean_bgr[0]))

        measurements.append(mean_rgb)

        logger.debug(f"Position {idx}: measured={mean_rgb}")

        if debug_img is not None:
            # Draw sampling region
            cv2.rectangle(debug_img, (x_start, y_start), (x_end, y_end), (0, 255, 0), 2)
            # Add label
            cv2.putText(
                debug_img,
                f"pos_{idx}: {mean_rgb}",
                (x_start + 5, y_start + 25),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 0, 255),
                1,
            )

    return measurements, debug_img


# ============================================================================
# Gradient Compensation Functions
# ============================================================================

GRADIENT_STRIP_WIDTH = 0.20  # Sample 20% width strips for gradient estimation
GRADIENT_MIN_CONFIDENCE = 0.3  # Below this, gradient estimate is unreliable


def sample_patches_extended(
    card_image: NDArray[np.uint8],
    debug: bool = False,
) -> tuple[list[PatchSamples], Optional[NDArray[np.uint8]]]:
    """Sample left/center/right strips from each patch region.

    For each of 3 patches, samples:
    - Left strip: leftmost 20% of patch (after margin)
    - Center: middle region
    - Right strip: rightmost 20% of patch (before margin)

    Args:
        card_image: Perspective-corrected card (800×566, BGR)
        debug: If True, return visualization with all sampling regions

    Returns:
        (samples, debug_image)
        - samples: [PatchSamples, PatchSamples, PatchSamples] for LEFT/MID/RIGHT patches
        - debug_image: Optional visualization
    """
    height, width = card_image.shape[:2]
    third_width = width // 3

    # Margins for the overall patch region
    margin_x = int(third_width * PATCH_MARGIN)
    margin_y = int(height * PATCH_MARGIN)

    # Strip width within the usable patch area
    usable_width = third_width - 2 * margin_x
    strip_width = int(usable_width * GRADIENT_STRIP_WIDTH)

    samples = []
    debug_img = card_image.copy() if debug else None

    for idx in [0, 1, 2]:  # LEFT, MIDDLE, RIGHT patches
        patch_x_start = idx * third_width + margin_x
        patch_x_end = (idx + 1) * third_width - margin_x
        y_start = margin_y
        y_end = height - margin_y

        # Left strip
        left_x_start = patch_x_start
        left_x_end = patch_x_start + strip_width
        left_region = card_image[y_start:y_end, left_x_start:left_x_end]
        left_bgr = left_region.mean(axis=(0, 1))
        left_rgb = (int(left_bgr[2]), int(left_bgr[1]), int(left_bgr[0]))

        # Right strip
        right_x_start = patch_x_end - strip_width
        right_x_end = patch_x_end
        right_region = card_image[y_start:y_end, right_x_start:right_x_end]
        right_bgr = right_region.mean(axis=(0, 1))
        right_rgb = (int(right_bgr[2]), int(right_bgr[1]), int(right_bgr[0]))

        # Center region (between strips)
        center_x_start = left_x_end
        center_x_end = right_x_start
        center_region = card_image[y_start:y_end, center_x_start:center_x_end]
        center_bgr = center_region.mean(axis=(0, 1))
        center_rgb = (int(center_bgr[2]), int(center_bgr[1]), int(center_bgr[0]))

        # Patch center X coordinate
        patch_center_x = (patch_x_start + patch_x_end) / 2

        sample = PatchSamples(
            left_rgb=left_rgb,
            center_rgb=center_rgb,
            right_rgb=right_rgb,
            patch_index=idx,
            center_x=patch_center_x,
        )
        samples.append(sample)

        logger.debug(
            f"Patch {idx}: left={left_rgb}, center={center_rgb}, right={right_rgb}, gradient={sample.gradient:.4f}"
        )

        if debug_img is not None:
            # Draw left strip (blue)
            cv2.rectangle(debug_img, (left_x_start, y_start), (left_x_end, y_end), (255, 0, 0), 2)
            # Draw right strip (red)
            cv2.rectangle(debug_img, (right_x_start, y_start), (right_x_end, y_end), (0, 0, 255), 2)
            # Draw center region (green)
            cv2.rectangle(debug_img, (center_x_start, y_start), (center_x_end, y_end), (0, 255, 0), 2)
            # Add gradient label
            cv2.putText(
                debug_img,
                f"g={sample.gradient:.3f}",
                (patch_x_start + 5, y_start + 25),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (255, 255, 255),
                1,
            )

    return samples, debug_img


def estimate_illumination_gradient(
    samples: list[PatchSamples],
) -> GradientInfo:
    """Estimate horizontal illumination gradient from patch samples.

    Computes gradient from each patch's left/right difference,
    then averages for robustness. Reports confidence based on
    agreement between patches.

    Args:
        samples: List of 3 PatchSamples

    Returns:
        GradientInfo with slope (brightness/pixel) and confidence

    Note:
        - Positive slope = left side brighter than right
        - Confidence near 1.0 = patches agree on gradient
        - Confidence near 0.0 = inconsistent gradients
    """
    if len(samples) != 3:
        raise ValueError(f"Expected 3 samples, got {len(samples)}")

    gradients = [s.gradient for s in samples]

    # Average gradient
    mean_gradient = np.mean(gradients)

    # Confidence: inverse of coefficient of variation
    # If all gradients are similar, confidence is high
    std_gradient = np.std(gradients)
    if abs(mean_gradient) < 0.001:
        # Near-zero gradient - check if consistently near zero
        confidence = 1.0 if std_gradient < 0.01 else 0.5
    else:
        cv = std_gradient / abs(mean_gradient)
        confidence = max(0.0, min(1.0, 1.0 - cv))

    logger.debug(
        f"Gradient estimation: gradients={[f'{g:.4f}' for g in gradients]}, "
        f"mean={mean_gradient:.4f}, confidence={confidence:.3f}"
    )

    return GradientInfo(slope=float(mean_gradient), confidence=float(confidence))


def normalize_for_gradient(
    samples: list[PatchSamples],
    gradient: GradientInfo,
) -> list[tuple[int, int, int]]:
    """Normalize center measurements to remove illumination gradient.

    Projects each patch's center measurement to the card's horizontal
    center, removing the illumination bias.

    Args:
        samples: List of 3 PatchSamples
        gradient: Estimated illumination gradient

    Returns:
        [(r,g,b), (r,g,b), (r,g,b)] — gradient-corrected center values

    Formula:
        corrected[i] = center[i] - gradient.slope * (patch_center_x[i] - card_center_x)
    """
    card_center_x = CANONICAL_CARD_WIDTH / 2  # 400

    normalized = []
    for sample in samples:
        # How much to adjust based on distance from card center
        offset = gradient.slope * (sample.center_x - card_center_x)

        # Apply offset to all channels equally (brightness adjustment)
        corrected = tuple(max(0, min(255, int(c - offset))) for c in sample.center_rgb)

        logger.debug(
            f"Patch {sample.patch_index}: center={sample.center_rgb}, offset={offset:.1f}, corrected={corrected}"
        )

        normalized.append(corrected)

    return normalized


def sample_and_normalize(
    card_image: NDArray[np.uint8],
    debug: bool = False,
) -> tuple[
    list[tuple[int, int, int]],
    list[tuple[int, int, int]],
    GradientInfo,
    Optional[NDArray[np.uint8]],
]:
    """Sample patches with gradient estimation and normalization.

    Combines extended sampling, gradient estimation, and normalization
    into a single call for the calibration pipeline.

    Args:
        card_image: Perspective-corrected card (800×566, BGR)
        debug: If True, return visualization

    Returns:
        (raw_measurements, normalized_measurements, gradient_info, debug_image)
        - raw_measurements: center values without adjustment (use for orientation)
        - normalized_measurements: gradient-corrected (use for white balance)
        - gradient_info: slope and confidence for diagnostics
        - debug_image: visualization if debug=True
    """
    samples, debug_img = sample_patches_extended(card_image, debug)
    gradient = estimate_illumination_gradient(samples)

    # Extract raw center measurements (for orientation detection)
    raw_measurements = [s.center_rgb for s in samples]

    # Compute normalized measurements (for color correction)
    normalized_measurements = normalize_for_gradient(samples, gradient)

    # Log warnings for steep gradients
    if abs(gradient.slope) > 0.05:
        logger.warning(
            f"Significant lighting gradient detected (slope={gradient.slope:.3f}). "
            "Consider improving lighting uniformity."
        )

    if gradient.confidence < GRADIENT_MIN_CONFIDENCE:
        logger.warning(f"Low gradient confidence ({gradient.confidence:.2f}). Lighting may be non-uniform or complex.")

    return raw_measurements, normalized_measurements, gradient, debug_img


# ============================================================================
# Clean API Functions
# ============================================================================


def sample_card(
    card_image: NDArray[np.uint8],
    debug: bool = False,
) -> tuple[CardSamples, Optional[NDArray[np.uint8]]]:
    """Sample the three regions of the card with gradient estimation.

    This is the primary sampling function for the clean API.
    Returns position-based samples without identity assumptions.

    Args:
        card_image: Perspective-corrected card image (800x566, BGR)
        debug: If True, return visualization image

    Returns:
        (CardSamples, debug_image)
        - CardSamples with left/middle/right samples and gradient info
        - debug_image: visualization if debug=True, else None
    """
    # Use extended sampling for gradient estimation
    patch_samples, debug_img = sample_patches_extended(card_image, debug)
    gradient = estimate_illumination_gradient(patch_samples)

    # Create positional samples from center values
    positions: list[str] = ["left", "middle", "right"]
    pos_samples = []
    for i, pos in enumerate(positions):
        pos_samples.append(
            PositionalSample(position=pos, rgb=patch_samples[i].center_rgb)  # type: ignore
        )

    samples = CardSamples(
        left=pos_samples[0],
        middle=pos_samples[1],
        right=pos_samples[2],
        gradient=gradient,
    )

    # Log warnings for problematic conditions
    if abs(gradient.slope) > 0.05:
        logger.warning(
            f"Significant lighting gradient detected (slope={gradient.slope:.3f}). "
            "Consider improving lighting uniformity."
        )

    if gradient.confidence < GRADIENT_MIN_CONFIDENCE:
        logger.warning(f"Low gradient confidence ({gradient.confidence:.2f}). Lighting may be non-uniform or complex.")

    return samples, debug_img


def detect_orientation(samples: CardSamples) -> OrientationResult:
    """Determine card orientation from brightness order.

    Platinum (~179) is always significantly darker than Off-White (~242)
    and White (~255). The darkest position identifies Platinum.

    Args:
        samples: CardSamples with position-based measurements

    Returns:
        OrientationResult with orientation info

    Raises:
        CalibrationError: If middle patch is darkest (ambiguous)
    """
    from image_calibrator.errors import CalibrationError

    # Get samples sorted by brightness (darkest first)
    sorted_samples = samples.by_brightness(ascending=True)
    darkest = sorted_samples[0]
    next_darkest = sorted_samples[1]

    # Compute confidence from brightness separation
    brightness_range = sorted_samples[2].brightness - sorted_samples[0].brightness
    if brightness_range > 0:
        separation = (next_darkest.brightness - darkest.brightness) / brightness_range
        confidence = min(1.0, separation)
    else:
        confidence = 0.0

    # Build brightness order for diagnostics
    brightness_order = [s.position for s in sorted_samples]

    # Check if patches are distinguishable
    if brightness_range < 5:
        logger.warning(
            f"Patches nearly indistinguishable (range={brightness_range:.1f}). "
            "Possible over/underexposure. Proceeding with best guess."
        )

    # Determine orientation based on darkest position
    if darkest.position == "left":
        # Correct orientation: Platinum on left
        logger.debug("Card orientation: correct (Platinum on left)")
        return OrientationResult(
            flipped_180=False,
            confidence=confidence,
            platinum_position="left",
            brightness_order=brightness_order,
        )

    elif darkest.position == "right":
        # Flipped 180°: Platinum on right
        logger.info("Card orientation: upside-down (Platinum on right, 180° rotation)")
        return OrientationResult(
            flipped_180=True,
            confidence=confidence,
            platinum_position="right",
            brightness_order=brightness_order,
        )

    else:
        # Middle is darkest — ambiguous
        raise CalibrationError(
            message="Card orientation ambiguous",
            details=(
                f"Middle patch is darkest ({darkest.brightness:.1f}), "
                f"which is unexpected. Brightnesses: "
                f"left={samples.left.brightness:.1f}, "
                f"middle={samples.middle.brightness:.1f}, "
                f"right={samples.right.brightness:.1f}. "
                f"Check card placement or lighting conditions."
            ),
        )


def build_correction_input(
    samples: CardSamples,
    orientation: OrientationResult,
) -> CorrectionInput:
    """Build correction input with guaranteed monotonicity.

    Maps samples to correction input based on detected orientation.
    Uses 3-point tone curve (Pt, OW, W) when brightness order is correct,
    or 2-point curve (Pt, W) when white measures darker than off-white.

    Args:
        samples: CardSamples with position-based measurements
        orientation: Detected orientation result

    Returns:
        CorrectionInput ready for compute_correction()

    Raises:
        CalibrationError: If off-white measures darker than platinum
    """
    from image_calibrator.errors import CalibrationError

    # Map positions to identities based on orientation
    if orientation.flipped_180:
        # Card is upside-down: right=Pt, middle=OW, left=W
        platinum_pos = "right"
        off_white_pos = "middle"
        white_pos = "left"
    else:
        # Card is correct: left=Pt, middle=OW, right=W
        platinum_pos = "left"
        off_white_pos = "middle"
        white_pos = "right"

    # Apply gradient normalization only if confidence is sufficient
    # When confidence is low, gradient correction can make things worse
    apply_gradient = samples.gradient.confidence >= GRADIENT_MIN_CONFIDENCE

    if apply_gradient:
        # Project each sample to the card's horizontal center
        card_center_x = CANONICAL_CARD_WIDTH / 2
        third_width = CANONICAL_CARD_WIDTH // 3

        normalized_samples = {}
        for sample in samples.as_list():
            # Get patch center x coordinate
            pos_idx = {"left": 0, "middle": 1, "right": 2}[sample.position]
            center_x = pos_idx * third_width + third_width / 2

            # Apply gradient correction
            offset = samples.gradient.slope * (center_x - card_center_x)
            corrected_rgb = tuple(max(0, min(255, int(c - offset))) for c in sample.rgb)
            normalized_samples[sample.position] = corrected_rgb
    else:
        # Use raw measurements when gradient is unreliable
        logger.debug(f"Skipping gradient correction (confidence={samples.gradient.confidence:.2f})")
        normalized_samples = {s.position: s.rgb for s in samples.as_list()}

    # Get normalized measurements for each patch
    platinum_rgb = normalized_samples[platinum_pos]
    off_white_rgb = normalized_samples[off_white_pos]
    white_rgb = normalized_samples[white_pos]

    platinum_brightness = int(np.mean(platinum_rgb))
    off_white_brightness = int(np.mean(off_white_rgb))
    white_brightness = int(np.mean(white_rgb))

    # Sanity check: off-white must be brighter than platinum
    if off_white_brightness <= platinum_brightness:
        raise CalibrationError(
            message="Invalid patch brightness order",
            details=(
                f"Off-white ({off_white_brightness}) measured darker than or equal to "
                f"platinum ({platinum_brightness}). This indicates a problem with "
                f"card detection or extreme lighting conditions."
            ),
        )

    # Check if white is brighter than off-white (expected)
    ambiguous_brightness = white_brightness <= off_white_brightness

    if ambiguous_brightness:
        logger.warning(
            f"White patch measured darker than or equal to off-white "
            f"(white={white_brightness}, off_white={off_white_brightness}). "
            f"Using 2-point tone curve (Platinum→White only). "
            f"This may indicate uneven lighting."
        )
        # 2-point curve: Platinum and White only
        tone_points = [
            ToneCurvePoint(
                measured=platinum_brightness,
                target=179,  # Platinum target
                measured_rgb=platinum_rgb,
                target_rgb=REFERENCE_PATCHES["platinum"],
                source="platinum",
            ),
            ToneCurvePoint(
                measured=white_brightness,
                target=255,  # White target
                measured_rgb=white_rgb,
                target_rgb=REFERENCE_PATCHES["white"],
                source="white",
            ),
        ]
    else:
        # 3-point curve: Platinum, Off-White, White
        tone_points = [
            ToneCurvePoint(
                measured=platinum_brightness,
                target=179,  # Platinum target
                measured_rgb=platinum_rgb,
                target_rgb=REFERENCE_PATCHES["platinum"],
                source="platinum",
            ),
            ToneCurvePoint(
                measured=off_white_brightness,
                target=242,  # Off-White target
                measured_rgb=off_white_rgb,
                target_rgb=REFERENCE_PATCHES["off_white"],
                source="off_white",
            ),
            ToneCurvePoint(
                measured=white_brightness,
                target=255,  # White target
                measured_rgb=white_rgb,
                target_rgb=REFERENCE_PATCHES["white"],
                source="white",
            ),
        ]

    # Sort by measured luminance (should already be sorted, but ensure)
    tone_points.sort(key=lambda p: p.measured)

    return CorrectionInput(
        white_rgb=white_rgb,
        tone_points=tone_points,
        orientation=orientation,
        ambiguous_brightness=ambiguous_brightness,
    )


def build_patch_diagnostics(
    samples: CardSamples,
    orientation: OrientationResult,
) -> list[PatchMeasurement]:
    """Build labeled patches for diagnostics and reporting.

    Creates PatchMeasurement objects with full identity and position info.
    Used for debugging and user-facing output, not for correction computation.

    Args:
        samples: CardSamples with position-based measurements
        orientation: Detected orientation result

    Returns:
        List of PatchMeasurement in canonical order [Platinum, Off-White, White]
    """
    # Map positions to identities based on orientation
    if orientation.flipped_180:
        position_to_identity = {
            "right": "platinum",
            "middle": "off_white",
            "left": "white",
        }
    else:
        position_to_identity = {
            "left": "platinum",
            "middle": "off_white",
            "right": "white",
        }

    # Calculate bboxes
    height, width = CANONICAL_CARD_HEIGHT, CANONICAL_CARD_WIDTH
    third_width = width // 3
    margin_x = int(third_width * PATCH_MARGIN)
    margin_y = int(height * PATCH_MARGIN)

    pos_to_idx = {"left": 0, "middle": 1, "right": 2}

    patches = []
    for sample in samples.as_list():
        identity = position_to_identity[sample.position]
        idx = pos_to_idx[sample.position]

        x_start = idx * third_width + margin_x
        y_start = margin_y
        patch_width = third_width - 2 * margin_x
        patch_height = height - 2 * margin_y

        patch = PatchMeasurement(
            name=identity,
            card_position=sample.position,  # type: ignore
            expected_rgb=REFERENCE_PATCHES[identity],
            measured_rgb=sample.rgb,
            bbox=(x_start, y_start, patch_width, patch_height),
        )
        patches.append(patch)

    # Sort to canonical order: [Platinum, Off-White, White]
    canonical_order = {"platinum": 0, "off_white": 1, "white": 2}
    patches.sort(key=lambda p: canonical_order[p.name])

    return patches


# ============================================================================
# Legacy Functions (kept for backward compatibility during migration)
# ============================================================================


def assign_patch_labels(
    measurements: list[tuple[int, int, int]],
) -> list[PatchMeasurement]:
    """Assign patch identities based on which position is darkest.

    Platinum (~179) is always significantly darker than Off-White (~242)
    and White (~255), even under lighting distortion. We use this as
    the anchor for orientation detection.

    Logic:
    1. Find darkest position: argmin(brightness)
    2. If darkest is LEFT → [Pt, OW, W] (correct orientation)
    3. If darkest is RIGHT → [W, OW, Pt] (flipped 180°)
    4. If darkest is MIDDLE → raise CalibrationError (ambiguous)

    Args:
        measurements: [(r,g,b), (r,g,b), (r,g,b)] for LEFT, MIDDLE, RIGHT positions

    Returns:
        [Platinum_patch, OffWhite_patch, White_patch] in canonical order

    Raises:
        CalibrationError: If middle patch is darkest (ambiguous orientation)
    """
    from image_calibrator.errors import CalibrationError

    if len(measurements) != 3:
        raise ValueError(f"Expected 3 measurements, got {len(measurements)}")

    # Compute brightness for each measurement
    brightnesses = [np.mean(rgb) for rgb in measurements]

    logger.debug(
        f"Brightness analysis: pos0={brightnesses[0]:.1f}, pos1={brightnesses[1]:.1f}, pos2={brightnesses[2]:.1f}"
    )

    # Check if patches are distinguishable
    brightness_range = max(brightnesses) - min(brightnesses)
    if brightness_range < 5:
        logger.warning(
            f"Patches nearly indistinguishable (range={brightness_range:.1f}). "
            "Possible over/underexposure. Proceeding with best guess."
        )

    # Find darkest patch - this is Platinum
    darkest_idx = int(np.argmin(brightnesses))

    if darkest_idx == 0:
        # Darkest is LEFT → correct orientation: [Pt, OW, W]
        identities = ["platinum", "off_white", "white"]
        logger.debug("Card orientation: correct (Platinum on left)")

    elif darkest_idx == 2:
        # Darkest is RIGHT → flipped 180°: [W, OW, Pt]
        identities = ["white", "off_white", "platinum"]
        logger.info("Card orientation: upside-down (Platinum on right, 180° rotation)")

    else:
        # Darkest is MIDDLE → ambiguous (shouldn't happen with valid card)
        raise CalibrationError(
            message="Card orientation ambiguous",
            details=(
                f"Middle patch is darkest (pos1={brightnesses[1]:.1f}), "
                f"which is unexpected. Patch brightnesses: "
                f"pos0={brightnesses[0]:.1f}, pos1={brightnesses[1]:.1f}, "
                f"pos2={brightnesses[2]:.1f}. "
                f"Check card placement or lighting conditions."
            ),
        )

    # Create PatchMeasurement objects with correct labels
    height, width = CANONICAL_CARD_HEIGHT, CANONICAL_CARD_WIDTH
    third_width = width // 3
    margin_x = int(third_width * PATCH_MARGIN)
    margin_y = int(height * PATCH_MARGIN)

    position_names = ["left", "middle", "right"]
    patches = []
    for i, identity in enumerate(identities):
        x_start = i * third_width + margin_x
        x_end = (i + 1) * third_width - margin_x
        y_start = margin_y
        y_end = height - margin_y

        patch = PatchMeasurement(
            name=identity,
            card_position=position_names[i],  # type: ignore
            expected_rgb=REFERENCE_PATCHES[identity],
            measured_rgb=measurements[i],
            bbox=(x_start, y_start, x_end - x_start, y_end - y_start),
        )
        patches.append(patch)

        logger.debug(f"Assigned {identity}: measured={measurements[i]}, expected={REFERENCE_PATCHES[identity]}")

    # Sort to canonical order: [Platinum, Off-White, White]
    canonical_order = {"platinum": 0, "off_white": 1, "white": 2}
    patches.sort(key=lambda p: canonical_order[p.name])

    return patches


def detect_card_with_rotation(
    image: NDArray[np.uint8],
    debug: bool = False,
) -> tuple[DetectionResult, NDArray[np.uint8]]:
    """Detect card, trying portrait orientation if landscape fails.

    The 180° ambiguity is resolved later by assign_patch_labels() using
    brightness order, so we only need to try one 90° rotation here.

    Args:
        image: Input image as BGR numpy array
        debug: If True, include intermediate images in result

    Returns:
        Tuple of (DetectionResult, image_for_extraction)
        - DetectionResult with card corners
        - image_for_extraction: the image to use for extract_card() (may be rotated)
    """
    # Try landscape first
    detection = detect_card(image, debug=debug)
    if detection.success:
        return detection, image

    # Try portrait (90° rotation)
    rotated = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
    detection = detect_card(rotated, debug=debug)

    if detection.success:
        # Return rotated image for extraction - corners are in rotated coords
        logger.debug("Card found in portrait orientation")
        return detection, rotated

    return detection, image


# ============================================================================
# High-level Detection Function
# ============================================================================


def detect_and_sample(
    image: NDArray[np.uint8],
    debug: bool = False,
) -> tuple[DetectionResult, list[PatchMeasurement], Optional[NDArray[np.uint8]], dict]:
    """Full detection pipeline: detect card, extract, and sample patches.

    Args:
        image: Input image as BGR numpy array
        debug: If True, return debug visualizations

    Returns:
        Tuple of (DetectionResult, patches, card_image, debug_images)

    Raises:
        CardNotFoundError: If no card detected
        AmbiguousDetectionError: If multiple candidates found
    """
    debug_images = {}

    # Detect card (tries portrait orientation if landscape fails)
    # Returns the image to use for extraction (may be rotated)
    detection, image_for_extraction = detect_card_with_rotation(image, debug=debug)

    if debug and detection.debug_images:
        debug_images.update(detection.debug_images)

    if not detection.success:
        if detection.error == "card_not_found":
            raise CardNotFoundError(details="No rectangle matching card aspect ratio found in image")
        elif detection.error == "ambiguous_detection":
            raise AmbiguousDetectionError(
                details="Multiple similar candidates found",
                candidate_count=2,  # At least 2
            )
        else:
            raise CardNotFoundError(details=detection.error)

    # Extract card from the same image detection used (handles rotation)
    card_image = extract_card(image_for_extraction, detection.card_corners)

    if debug:
        debug_images["card"] = card_image

    # Sample patches
    patches, patches_debug = sample_patches(card_image, debug=debug)

    if debug and patches_debug is not None:
        debug_images["patches"] = patches_debug

    return detection, patches, card_image, debug_images
