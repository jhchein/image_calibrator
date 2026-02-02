"""Color correction module.

Computes and applies per-channel LUT correction based on patch measurements.
"""

import logging
from typing import Optional

import numpy as np
from numpy.typing import NDArray

from .models import (
    ChannelCurve,
    CorrectionParams,
    PatchMeasurement,
    NEUTRAL_PATCHES,
)

logger = logging.getLogger(__name__)

# ============================================================================
# Configuration Constants
# ============================================================================

# Anomaly thresholds
WHITE_CLIPPED_THRESHOLD = 250
WHITE_DARK_THRESHOLD = 200
BLACK_BRIGHT_THRESHOLD = 60
COLOR_CAST_THRESHOLD = 30

# Neutral patch names in order (darkest to brightest)
NEUTRAL_ORDER = ["black", "dark_gray", "mid_gray", "light_gray", "white"]


# ============================================================================
# Correction Computation
# ============================================================================


def compute_correction(patches: list[PatchMeasurement]) -> CorrectionParams:
    """Compute per-channel correction from neutral patches.

    Args:
        patches: List of PatchMeasurement (must include at least black and white)

    Returns:
        CorrectionParams with channel curves and diagnostics

    Raises:
        ValueError: If fewer than 2 valid neutral patches
    """
    # Filter to neutral patches only
    neutral_patches = {p.name: p for p in patches if p.name in NEUTRAL_PATCHES}

    if len(neutral_patches) < 2:
        raise ValueError(
            f"Need at least 2 neutral patches, got {len(neutral_patches)}"
        )

    if "black" not in neutral_patches or "white" not in neutral_patches:
        raise ValueError("Must have at least black and white patches")

    # Detect anomalies
    warnings = _detect_anomalies(neutral_patches)

    # Compute white balance factors (informational)
    white_patch = neutral_patches["white"]
    wb_factors = _compute_white_balance(white_patch.measured_rgb)

    # Detect color cast
    color_cast = _detect_color_cast(white_patch.measured_rgb)

    # Build per-channel curves
    channel_curves = _build_channel_curves(neutral_patches)

    return CorrectionParams(
        white_balance_factors=wb_factors,
        channel_curves=channel_curves,
        color_cast=color_cast,
        warnings=warnings,
    )


def _detect_anomalies(neutral_patches: dict[str, PatchMeasurement]) -> list[str]:
    """Detect lighting anomalies from patch measurements."""
    warnings: list[str] = []

    # Check white patch
    if "white" in neutral_patches:
        white_rgb = neutral_patches["white"].measured_rgb
        white_brightness = sum(white_rgb) / 3

        if white_brightness > WHITE_CLIPPED_THRESHOLD:
            warnings.append("overexposed")
            logger.warning(f"White patch overexposed: {white_rgb}")
        elif white_brightness < WHITE_DARK_THRESHOLD:
            warnings.append("underexposed")
            logger.warning(f"White patch underexposed: {white_rgb}")

    # Check black patch
    if "black" in neutral_patches:
        black_rgb = neutral_patches["black"].measured_rgb
        black_brightness = sum(black_rgb) / 3

        if black_brightness > BLACK_BRIGHT_THRESHOLD:
            warnings.append("low_shadow_contrast")
            logger.warning(f"Black patch too bright: {black_rgb}")

    # Check monotonicity
    if not _check_monotonicity(neutral_patches):
        warnings.append("non_monotonic")
        logger.warning("Neutral patches are not monotonically increasing")

    return warnings


def _check_monotonicity(neutral_patches: dict[str, PatchMeasurement]) -> bool:
    """Check if neutral patches are monotonically increasing in brightness."""
    brightnesses = []
    for name in NEUTRAL_ORDER:
        if name in neutral_patches:
            rgb = neutral_patches[name].measured_rgb
            brightnesses.append((name, sum(rgb) / 3))

    for i in range(1, len(brightnesses)):
        if brightnesses[i][1] <= brightnesses[i - 1][1]:
            logger.debug(
                f"Non-monotonic: {brightnesses[i-1][0]}={brightnesses[i-1][1]:.1f} "
                f">= {brightnesses[i][0]}={brightnesses[i][1]:.1f}"
            )
            return False

    return True


def _compute_white_balance(white_rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    """Compute white balance factors from white patch measurement."""
    r, g, b = white_rgb
    target = 255.0

    # Avoid division by zero
    r_factor = target / max(r, 1)
    g_factor = target / max(g, 1)
    b_factor = target / max(b, 1)

    return (r_factor, g_factor, b_factor)


def _detect_color_cast(white_rgb: tuple[int, int, int]) -> Optional[str]:
    """Detect color cast direction from white patch."""
    r, g, b = white_rgb

    if r - b > COLOR_CAST_THRESHOLD:
        return "warm"
    elif b - r > COLOR_CAST_THRESHOLD:
        return "cool"

    return None


def _build_channel_curves(
    neutral_patches: dict[str, PatchMeasurement],
) -> dict[str, ChannelCurve]:
    """Build per-channel tone curves from neutral patches.

    For each channel, creates a curve mapping measured → target values.
    Points are sorted by measured value and monotonicity is enforced.
    """
    curves: dict[str, ChannelCurve] = {}

    for channel_idx, channel_name in enumerate(["R", "G", "B"]):
        points: list[tuple[int, int]] = []

        # Add points from each neutral patch
        for name in NEUTRAL_ORDER:
            if name not in neutral_patches:
                continue

            patch = neutral_patches[name]
            measured = patch.measured_rgb[channel_idx]
            target = patch.expected_rgb[channel_idx]
            points.append((measured, target))

        # Sort by measured value
        points.sort(key=lambda p: p[0])

        # Enforce monotonicity
        points = _enforce_monotonicity(points)

        curves[channel_name] = ChannelCurve(channel=channel_name, points=points)
        logger.debug(f"Channel {channel_name} curve: {points}")

    return curves


def _enforce_monotonicity(points: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Ensure target values are monotonically non-decreasing.

    If a target is less than the previous target, set it equal to previous.
    """
    if len(points) <= 1:
        return points

    result = [points[0]]
    for measured, target in points[1:]:
        # Target must be at least as large as previous
        prev_target = result[-1][1]
        adjusted_target = max(target, prev_target)
        result.append((measured, adjusted_target))

    return result


# ============================================================================
# Correction Application
# ============================================================================


def apply_correction(
    image: NDArray[np.uint8],
    params: CorrectionParams,
) -> NDArray[np.uint8]:
    """Apply LUT correction to image.

    Args:
        image: Input image (BGR, uint8)
        params: Correction parameters with channel curves

    Returns:
        Corrected image (BGR, uint8)
    """
    # Build LUTs for each channel
    luts = {}
    for channel_name in ["R", "G", "B"]:
        if channel_name not in params.channel_curves:
            # Identity LUT if channel missing
            luts[channel_name] = np.arange(256, dtype=np.uint8)
        else:
            curve = params.channel_curves[channel_name]
            luts[channel_name] = _build_lut(curve.points)

    # Apply LUTs (image is BGR)
    result = image.copy()
    result[:, :, 2] = luts["R"][image[:, :, 2]]  # R channel
    result[:, :, 1] = luts["G"][image[:, :, 1]]  # G channel
    result[:, :, 0] = luts["B"][image[:, :, 0]]  # B channel

    return result


def _build_lut(points: list[tuple[int, int]]) -> NDArray[np.uint8]:
    """Build 256-entry LUT from curve points using linear interpolation.

    Args:
        points: List of (measured, target) pairs, sorted by measured

    Returns:
        256-entry lookup table
    """
    if not points:
        return np.arange(256, dtype=np.uint8)

    # Extract x (measured) and y (target) arrays
    x = np.array([p[0] for p in points], dtype=np.float32)
    y = np.array([p[1] for p in points], dtype=np.float32)

    # Add endpoints if not present
    if x[0] > 0:
        x = np.concatenate([[0], x])
        y = np.concatenate([[0], y])
    if x[-1] < 255:
        x = np.concatenate([x, [255]])
        y = np.concatenate([y, [255]])

    # Interpolate for all 256 values
    lut = np.interp(np.arange(256), x, y)

    # Clip and convert to uint8
    lut = np.clip(lut, 0, 255).astype(np.uint8)

    return lut
