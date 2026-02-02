"""Data classes for image calibration v2.0 (ArUco-based)."""

from dataclasses import dataclass, field
from typing import Literal, Optional

import numpy as np
from numpy.typing import NDArray


# ============================================================================
# Type Aliases
# ============================================================================

Channel = Literal["R", "G", "B"]


# ============================================================================
# Detection Data Structures
# ============================================================================


@dataclass
class MarkerDetection:
    """Single ArUco marker detection result.

    Attributes:
        marker_id: ArUco marker ID (0-3)
        corners: 4×2 array of corner positions, clockwise from top-left
    """

    marker_id: int
    corners: NDArray[np.float32]

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "marker_id": self.marker_id,
            "corners": self.corners.tolist(),
        }


@dataclass
class CardDetection:
    """ArUco-based card detection result.

    Attributes:
        success: Whether detection succeeded (≥3 markers found)
        markers: List of detected markers (0-4 items)
        card_quad: 4×2 array of outer card corners, or None if failed
                   Order: [top-left, top-right, bottom-left, bottom-right]
        confidence: Detection confidence (markers_found / 4)
        error: Error message if detection failed
    """

    success: bool
    markers: list[MarkerDetection] = field(default_factory=list)
    card_quad: Optional[NDArray[np.float32]] = None
    confidence: float = 0.0
    error: Optional[str] = None

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "success": self.success,
            "markers": [m.to_dict() for m in self.markers],
            "card_quad": self.card_quad.tolist() if self.card_quad is not None else None,
            "confidence": round(self.confidence, 2),
            "error": self.error,
        }


# ============================================================================
# Correction Data Structures
# ============================================================================


@dataclass
class ChannelCurve:
    """Tone curve for a single color channel.

    Maps measured values to target values for one channel (R, G, or B).
    Used for per-channel correction that handles both color cast and
    luminance adjustment in a single step.

    Attributes:
        channel: Which channel ("R", "G", "B")
        points: List of (measured, target) pairs, sorted by measured value
    """

    channel: Channel
    points: list[tuple[int, int]] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "channel": self.channel,
            "points": self.points,
        }


@dataclass
class PatchMeasurement:
    """Measured RGB values for a reference patch.

    Attributes:
        name: Patch identifier ("black", "dark_gray", ..., "slate")
        expected_rgb: Target sRGB values (0-255)
        measured_rgb: Sampled sRGB values (0-255)
        bbox: Sample region in canonical card space (x, y, width, height)
    """

    name: str
    expected_rgb: tuple[int, int, int]
    measured_rgb: tuple[int, int, int]
    bbox: tuple[int, int, int, int] = (0, 0, 0, 0)

    def color_difference(self) -> float:
        """Calculate Euclidean distance between expected and measured RGB."""
        return float(
            np.sqrt(
                sum(
                    (e - m) ** 2
                    for e, m in zip(self.expected_rgb, self.measured_rgb)
                )
            )
        )

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "name": self.name,
            "expected": list(self.expected_rgb),
            "measured": list(self.measured_rgb),
            "bbox": list(self.bbox),
            "color_difference": round(self.color_difference(), 2),
        }


@dataclass
class CorrectionParams:
    """Computed correction parameters.

    Attributes:
        white_balance_factors: Per-channel multipliers (R, G, B).
            Computed for diagnostics but not applied separately.
            The per-channel curves absorb the white balance correction.
        channel_curves: Per-channel tone curves (R, G, B).
            Each channel has its own LUT mapping measured to target values.
        color_cast: Detected cast direction ("warm", "cool", or None)
        warnings: List of anomaly warnings
    """

    white_balance_factors: tuple[float, float, float]
    channel_curves: dict[str, ChannelCurve] = field(default_factory=dict)
    color_cast: Optional[str] = None
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "white_balance": [round(f, 4) for f in self.white_balance_factors],
            "channel_curves": {k: v.to_dict() for k, v in self.channel_curves.items()},
            "color_cast": self.color_cast,
            "warnings": self.warnings,
        }


# ============================================================================
# Pipeline Result
# ============================================================================


@dataclass
class CalibrationResult:
    """Full result of calibration pipeline.

    Attributes:
        success: Whether calibration succeeded
        normalized_image: Corrected image as numpy array (sRGB uint8) or None
        detection: Card detection result
        patches: List of patch measurements
        correction: Correction parameters applied (or None if failed)
        error: Error code if failed
        details: Human-readable explanation
    """

    success: bool
    normalized_image: Optional[NDArray[np.uint8]] = None
    detection: Optional[CardDetection] = None
    patches: list[PatchMeasurement] = field(default_factory=list)
    correction: Optional[CorrectionParams] = None
    error: Optional[str] = None
    details: Optional[str] = None

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        result = {
            "success": self.success,
            "error": self.error,
            "details": self.details,
        }
        if self.detection:
            result["detection"] = self.detection.to_dict()
        if self.patches:
            result["patches"] = {p.name: p.to_dict() for p in self.patches}
        if self.correction:
            result["correction"] = self.correction.to_dict()
        return result


# ============================================================================
# Reference Patch Definitions
# ============================================================================

# Neutral patches - reliable sRGB values for correction
NEUTRAL_PATCHES: dict[str, tuple[int, int, int]] = {
    "black": (30, 30, 30),
    "dark_gray": (90, 90, 90),
    "mid_gray": (128, 128, 128),
    "light_gray": (192, 192, 192),
    "white": (255, 255, 255),
}

# Color patches - approximate sRGB (actual values depend on printer)
COLOR_PATCHES: dict[str, tuple[int, int, int]] = {
    "warm": (230, 150, 80),
    "cool": (80, 180, 200),
    "tan": (200, 175, 145),
    "slate": (140, 155, 175),
}

# Combined reference for all patches
REFERENCE_PATCHES: dict[str, tuple[int, int, int]] = {
    **NEUTRAL_PATCHES,
    **COLOR_PATCHES,
}
