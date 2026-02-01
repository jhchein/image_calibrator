"""Color correction module for image calibration.

Computes and applies color corrections based on measured reference patch values.
"""

import logging
from typing import Union

import numpy as np
from numpy.typing import NDArray

from image_calibrator.models import ChannelCurve, CorrectionInput, CorrectionParams, PatchMeasurement, ToneCurvePoint

logger = logging.getLogger(__name__)

# ============================================================================
# Reference Values
# ============================================================================

# Target RGB values for each patch
TARGET_PLATINUM = (179, 179, 179)
TARGET_OFF_WHITE = (242, 242, 242)
TARGET_WHITE = (255, 255, 255)

# Anomaly thresholds
WHITE_OVEREXPOSED_THRESHOLD = 250
WHITE_UNDEREXPOSED_THRESHOLD = 200
PLATINUM_TOO_BRIGHT_THRESHOLD = 200
PLATINUM_TOO_DARK_THRESHOLD = 150
COLOR_CAST_THRESHOLD = 15
STRONG_COLOR_CAST_THRESHOLD = 20


# ============================================================================
# Clean API - Correction Computation
# ============================================================================


def compute_correction_from_input(input: CorrectionInput) -> CorrectionParams:
    """Compute per-channel correction curves from CorrectionInput.

    Builds three independent tone curves (R, G, B) that map measured values
    directly to target values. This absorbs both white balance and luminance
    correction into a single step per channel.

    Args:
        input: CorrectionInput with white_rgb and sorted tone_points

    Returns:
        CorrectionParams with per-channel curves
    """
    warnings = []

    # Check if 2-point fallback was used
    if input.ambiguous_brightness:
        warnings.append("ambiguous_brightness")
        logger.info("Using 2-point tone curve due to ambiguous brightness order")

    white_rgb = input.white_rgb
    white_avg = sum(white_rgb) / 3

    # Check for exposure issues
    if white_avg > WHITE_OVEREXPOSED_THRESHOLD:
        warnings.append("overexposed")
        logger.warning(f"White patch overexposed: avg={white_avg:.1f}")
    elif white_avg < WHITE_UNDEREXPOSED_THRESHOLD:
        warnings.append("underexposed")
        logger.warning(f"White patch underexposed: avg={white_avg:.1f}")

    # Compute white balance factors (INFORMATIONAL ONLY - not applied separately)
    wb_factors = tuple(TARGET_WHITE[i] / max(white_rgb[i], 1) for i in range(3))

    logger.debug(
        f"White balance factors (informational): R={wb_factors[0]:.4f}, G={wb_factors[1]:.4f}, B={wb_factors[2]:.4f}"
    )

    # Find platinum point for color cast detection
    platinum_point = next((p for p in input.tone_points if p.source == "platinum"), None)
    if platinum_point:
        plat_rgb = platinum_point.measured_rgb
        plat_avg = sum(plat_rgb) / 3

        if plat_avg > PLATINUM_TOO_BRIGHT_THRESHOLD:
            warnings.append("low_contrast")
        elif plat_avg < PLATINUM_TOO_DARK_THRESHOLD:
            warnings.append("high_contrast")

        # Check for color cast
        color_cast = None
        if abs(plat_rgb[0] - plat_rgb[2]) > COLOR_CAST_THRESHOLD:
            color_cast = "warm" if plat_rgb[0] > plat_rgb[2] else "cool"

            if abs(plat_rgb[0] - plat_rgb[2]) > STRONG_COLOR_CAST_THRESHOLD:
                warnings.append("strong_color_cast")

            logger.info(f"Detected {color_cast} color cast (R-B diff: {plat_rgb[0] - plat_rgb[2]})")
    else:
        color_cast = None

    # Build per-channel curves from tone points
    # Each channel gets its own curve: measured_rgb[i] -> target_rgb[i]
    channel_curves = _build_per_channel_curves(input.tone_points)

    # Legacy tone curve (deprecated, kept for backward compatibility)
    tone_curve = [(0, 0)]
    for point in input.tone_points:
        tone_curve.append((point.measured, point.target))

    return CorrectionParams(
        white_balance_factors=wb_factors,
        channel_curves=channel_curves,
        tone_curve=tone_curve,
        color_cast=color_cast,
        warnings=warnings,
    )


def _build_per_channel_curves(
    tone_points: list[ToneCurvePoint],
) -> dict[str, ChannelCurve]:
    """Build per-channel tone curves from tone points.

    Each channel (R, G, B) gets its own curve mapping measured values
    to target values. Curves are guaranteed to be monotonically increasing.

    Args:
        tone_points: List of ToneCurvePoint with measured_rgb and target_rgb

    Returns:
        Dict with "R", "G", "B" keys mapping to ChannelCurve objects
    """
    channel_names = ["R", "G", "B"]
    channel_curves = {}

    for i, name in enumerate(channel_names):
        # Extract points for this channel
        points = [(0, 0)]  # Black point anchor

        for tp in tone_points:
            measured = tp.measured_rgb[i]
            target = tp.target_rgb[i]
            points.append((measured, target))

        # Sort by measured value
        points.sort(key=lambda p: p[0])

        # Enforce monotonicity: each target must be >= previous target
        monotonic_points = [points[0]]
        for j in range(1, len(points)):
            measured, target = points[j]
            prev_target = monotonic_points[-1][1]
            if target < prev_target:
                logger.debug(
                    f"Channel {name}: clamping target {target} to {prev_target} for monotonicity at measured={measured}"
                )
                target = prev_target
            monotonic_points.append((measured, target))

        channel_curves[name] = ChannelCurve(
            channel=name,
            points=monotonic_points,
        )

        logger.debug(f"Channel {name} curve: {monotonic_points}")

    return channel_curves


# ============================================================================
# Legacy API - Correction Computation
# ============================================================================


def compute_correction(
    patches_or_input: Union[list[PatchMeasurement], CorrectionInput],
) -> CorrectionParams:
    """Compute correction parameters from measured patches or CorrectionInput.

    Supports both legacy (list of PatchMeasurement) and new (CorrectionInput) APIs.
    When using CorrectionInput, monotonicity is guaranteed.

    Args:
        patches_or_input: Either a list of PatchMeasurement or CorrectionInput

    Returns:
        CorrectionParams with computed correction factors
    """
    # Dispatch to new API if CorrectionInput
    if isinstance(patches_or_input, CorrectionInput):
        return compute_correction_from_input(patches_or_input)

    # Legacy path: list of PatchMeasurement
    patches = patches_or_input
    warnings = []

    # Find patches by name
    patch_dict = {p.name: p for p in patches}
    platinum = patch_dict.get("platinum")
    off_white = patch_dict.get("off_white")
    white = patch_dict.get("white")

    if not all([platinum, white]):
        raise ValueError("Missing required patches (platinum, white)")

    # Analyze white patch
    white_rgb = white.measured_rgb
    white_avg = sum(white_rgb) / 3

    if white_avg > WHITE_OVEREXPOSED_THRESHOLD:
        warnings.append("overexposed")
        logger.warning(f"White patch overexposed: avg={white_avg:.1f}")
    elif white_avg < WHITE_UNDEREXPOSED_THRESHOLD:
        warnings.append("underexposed")
        logger.warning(f"White patch underexposed: avg={white_avg:.1f}")

    # Compute white balance factors
    # Avoid division by zero
    wb_factors = tuple(TARGET_WHITE[i] / max(white_rgb[i], 1) for i in range(3))

    logger.debug(f"White balance factors: R={wb_factors[0]:.4f}, G={wb_factors[1]:.4f}, B={wb_factors[2]:.4f}")

    # Detect color cast from platinum patch
    plat_rgb = platinum.measured_rgb
    plat_avg = sum(plat_rgb) / 3

    if plat_avg > PLATINUM_TOO_BRIGHT_THRESHOLD:
        warnings.append("low_contrast")
    elif plat_avg < PLATINUM_TOO_DARK_THRESHOLD:
        warnings.append("high_contrast")

    # Check for color cast
    color_cast = None
    r_diff = plat_rgb[0] - plat_avg
    b_diff = plat_rgb[2] - plat_avg

    if abs(plat_rgb[0] - plat_rgb[2]) > COLOR_CAST_THRESHOLD:
        if plat_rgb[0] > plat_rgb[2]:
            color_cast = "warm"
        else:
            color_cast = "cool"

        if abs(plat_rgb[0] - plat_rgb[2]) > STRONG_COLOR_CAST_THRESHOLD:
            warnings.append("strong_color_cast")

        logger.info(f"Detected {color_cast} color cast (R-B diff: {plat_rgb[0] - plat_rgb[2]})")

    # Build tone curve from three points
    tone_curve = []

    # Add black point (implicit)
    tone_curve.append((0, 0))

    # Add measured points
    plat_luminance = int(sum(plat_rgb) / 3)
    tone_curve.append((plat_luminance, TARGET_PLATINUM[0]))

    if off_white:
        ow_luminance = int(sum(off_white.measured_rgb) / 3)
        tone_curve.append((ow_luminance, TARGET_OFF_WHITE[0]))

    white_luminance = int(sum(white_rgb) / 3)
    tone_curve.append((white_luminance, TARGET_WHITE[0]))

    # Sort by input value
    tone_curve.sort(key=lambda x: x[0])

    return CorrectionParams(
        white_balance_factors=wb_factors,
        tone_curve=tone_curve,
        color_cast=color_cast,
        warnings=warnings,
    )


def apply_correction(
    image: NDArray[np.uint8],
    params: CorrectionParams,
) -> NDArray[np.uint8]:
    """Apply per-channel correction to image.

    Uses the per-channel curves to correct both color cast and luminance
    in a single step. Each channel (R, G, B) has its own LUT.

    If per-channel curves are not available (legacy params), falls back
    to the old WB + tone curve approach.

    Args:
        image: Input image as BGR numpy array
        params: Correction parameters to apply

    Returns:
        Corrected image as BGR numpy array (uint8)
    """
    # Check if we have per-channel curves (new API)
    if params.channel_curves:
        return _apply_per_channel_correction(image, params)

    # Legacy fallback: WB + single tone curve
    return _apply_legacy_correction(image, params)


def _apply_per_channel_correction(
    image: NDArray[np.uint8],
    params: CorrectionParams,
) -> NDArray[np.uint8]:
    """Apply per-channel LUT correction.

    Each channel (R, G, B) gets its own LUT that maps measured values
    directly to target values. This combines WB and tone correction.

    Args:
        image: Input image as BGR numpy array
        params: Correction parameters with channel_curves

    Returns:
        Corrected image as BGR numpy array (uint8)
    """
    # Build LUTs for each channel
    # OpenCV uses BGR order, so we map: B=index 0, G=index 1, R=index 2
    channel_map = {"B": 0, "G": 1, "R": 2}

    result = image.copy()

    for channel_name, curve in params.channel_curves.items():
        channel_idx = channel_map[channel_name]
        lut = _build_channel_lut(curve.points)
        result[:, :, channel_idx] = lut[image[:, :, channel_idx]]

    logger.debug(
        f"Applied per-channel correction: "
        f"R={len(params.channel_curves.get('R', ChannelCurve('R')).points)} pts, "
        f"G={len(params.channel_curves.get('G', ChannelCurve('G')).points)} pts, "
        f"B={len(params.channel_curves.get('B', ChannelCurve('B')).points)} pts"
    )

    return result


def _build_channel_lut(points: list[tuple[int, int]]) -> NDArray[np.uint8]:
    """Build a 256-entry LUT from channel curve points.

    Linear interpolation between points. Values beyond the last point
    are clamped to 255 (Option A from design).

    Args:
        points: List of (measured, target) pairs, sorted by measured

    Returns:
        LUT as numpy array of shape (256,)
    """
    lut = np.zeros(256, dtype=np.uint8)

    # Ensure we have at least start and end points
    if not points:
        return np.arange(256, dtype=np.uint8)  # Identity

    # Add endpoint if not present (clamp to 255)
    pts = list(points)
    if pts[0][0] != 0:
        pts.insert(0, (0, 0))
    if pts[-1][0] < 255:
        # Clamp: everything beyond last measured point maps to last target (capped at 255)
        last_target = min(255, pts[-1][1])
        pts.append((255, last_target))

    # Linear interpolation between points
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]

        for x in range(x1, x2 + 1):
            if x2 == x1:
                lut[x] = min(255, max(0, y1))
            else:
                t = (x - x1) / (x2 - x1)
                y = y1 + t * (y2 - y1)
                lut[x] = min(255, max(0, int(y)))

    return lut


def _apply_legacy_correction(
    image: NDArray[np.uint8],
    params: CorrectionParams,
) -> NDArray[np.uint8]:
    """Legacy correction: tone curve + white balance.

    DEPRECATED: Use per-channel curves instead.

    Args:
        image: Input image as BGR numpy array
        params: Correction parameters

    Returns:
        Corrected image as BGR numpy array (uint8)
    """
    img_float = image.astype(np.float32)

    # Step 1: Apply tone curve
    if len(params.tone_curve) > 2:
        lut = build_tone_lut(params.tone_curve)
        for i in range(3):
            channel = np.clip(img_float[:, :, i], 0, 255).astype(np.uint8)
            img_float[:, :, i] = lut[channel].astype(np.float32)

    # Step 2: Apply white balance
    wb_bgr = (
        params.white_balance_factors[2],  # B
        params.white_balance_factors[1],  # G
        params.white_balance_factors[0],  # R
    )
    for i in range(3):
        img_float[:, :, i] *= wb_bgr[i]

    return np.clip(img_float, 0, 255).astype(np.uint8)


def build_tone_lut(
    tone_curve: list[tuple[int, int]] | list["ToneCurvePoint"],
) -> NDArray[np.uint8]:
    """Build a 256-entry lookup table from tone curve points.

    The LUT is guaranteed to be monotonically non-decreasing.
    If input points would create a non-monotonic curve, the output
    values are adjusted to maintain monotonicity.

    Args:
        tone_curve: List of (input, output) pairs OR ToneCurvePoint objects

    Returns:
        LUT as numpy array of shape (256,), monotonically non-decreasing
    """
    from image_calibrator.models import ToneCurvePoint

    lut = np.zeros(256, dtype=np.uint8)

    # Convert ToneCurvePoint to tuples if needed
    if tone_curve and isinstance(tone_curve[0], ToneCurvePoint):
        points = [(p.measured, p.target) for p in tone_curve]
    else:
        points = list(tone_curve)

    # Ensure we have endpoints and sort by input
    points = sorted(points, key=lambda p: p[0])
    if not points or points[0][0] != 0:
        points.insert(0, (0, 0))
    if points[-1][0] != 255:
        # Extrapolate from last two points
        if len(points) >= 2:
            x1, y1 = points[-2]
            x2, y2 = points[-1]
            if x2 > x1:
                slope = (y2 - y1) / (x2 - x1)
                y_255 = int(y2 + slope * (255 - x2))
                y_255 = max(0, min(255, y_255))
                points.append((255, y_255))
            else:
                points.append((255, 255))
        else:
            points.append((255, 255))

    # Enforce monotonicity in output values BEFORE interpolation
    # Each output must be >= previous output
    for i in range(1, len(points)):
        x, y = points[i]
        prev_y = points[i - 1][1]
        if y < prev_y:
            logger.warning(
                f"Tone curve point ({x}, {y}) would break monotonicity "
                f"(previous output was {prev_y}). Adjusting to {prev_y}."
            )
            points[i] = (x, prev_y)

    # Linear interpolation between points
    for i in range(len(points) - 1):
        x1, y1 = points[i]
        x2, y2 = points[i + 1]

        for x in range(x1, x2 + 1):
            if x2 == x1:
                lut[x] = y1
            else:
                t = (x - x1) / (x2 - x1)
                lut[x] = int(y1 + t * (y2 - y1))

    return lut
