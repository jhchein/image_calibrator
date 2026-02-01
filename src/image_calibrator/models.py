"""Data classes for image calibration results."""

from dataclasses import dataclass, field
from typing import Literal, Optional

import numpy as np
from numpy.typing import NDArray

# ============================================================================
# Position Type
# ============================================================================

Position = Literal["left", "middle", "right"]


# ============================================================================
# New Clean Data Structures
# ============================================================================


@dataclass
class PositionalSample:
    """RGB measurement at a known position on the card.

    This is a position-based sample with no identity assumption.
    The position refers to the physical location in canonical card space
    (after perspective correction).

    Attributes:
        position: Physical location ("left", "middle", "right")
        rgb: Measured RGB values (0-255)
    """

    position: Position
    rgb: tuple[int, int, int]

    @property
    def brightness(self) -> float:
        """Mean luminance of the RGB values."""
        return float(np.mean(self.rgb))

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "position": self.position,
            "rgb": list(self.rgb),
            "brightness": round(self.brightness, 1),
        }


@dataclass
class CardSamples:
    """Raw samples from the three card regions, keyed by position.

    This structure contains position-based measurements before any
    identity assignment. Used for orientation detection and correction.

    Attributes:
        left: Sample from left third of card
        middle: Sample from middle third of card
        right: Sample from right third of card
        gradient: Estimated illumination gradient across card
    """

    left: PositionalSample
    middle: PositionalSample
    right: PositionalSample
    gradient: "GradientInfo"

    def by_brightness(self, ascending: bool = True) -> list[PositionalSample]:
        """Return samples sorted by brightness.

        Args:
            ascending: If True, darkest first. If False, brightest first.

        Returns:
            List of samples sorted by brightness.
        """
        samples = [self.left, self.middle, self.right]
        return sorted(samples, key=lambda s: s.brightness, reverse=not ascending)

    def as_list(self) -> list[PositionalSample]:
        """Return samples as list in positional order [left, middle, right]."""
        return [self.left, self.middle, self.right]

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "left": self.left.to_dict(),
            "middle": self.middle.to_dict(),
            "right": self.right.to_dict(),
            "gradient": self.gradient.to_dict(),
        }


@dataclass
class OrientationResult:
    """Result of orientation detection.

    Determines whether the card is correctly oriented or flipped 180°
    based on which position contains the darkest patch (Platinum).

    Attributes:
        flipped_180: True if card is upside-down (Platinum on right)
        confidence: Separation between darkest and next-darkest (0-1)
        platinum_position: Which position contains Platinum
        brightness_order: Positions sorted darkest to brightest (for diagnostics)
    """

    flipped_180: bool
    confidence: float
    platinum_position: Position
    brightness_order: list[Position]

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "flipped_180": self.flipped_180,
            "confidence": round(self.confidence, 3),
            "platinum_position": self.platinum_position,
            "brightness_order": self.brightness_order,
        }


@dataclass
class ToneCurvePoint:
    """A single point on the tone curve.

    Maps a measured luminance to a target luminance.
    Points are sorted by measured value to ensure monotonicity.

    Attributes:
        measured: Observed luminance (0-255)
        target: Desired luminance (0-255)
        measured_rgb: Full RGB measurement (for per-channel correction)
        target_rgb: Full RGB target (for per-channel correction)
        source: Optional label for diagnostics ("platinum", "off_white", "white")
    """

    measured: int  # luminance
    target: int  # luminance
    measured_rgb: tuple[int, int, int]
    target_rgb: tuple[int, int, int]
    source: str = ""

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "measured": self.measured,
            "target": self.target,
            "measured_rgb": list(self.measured_rgb),
            "target_rgb": list(self.target_rgb),
            "source": self.source,
        }


Channel = Literal["R", "G", "B"]


@dataclass
class ChannelCurve:
    """Tone curve for a single color channel.

    Maps measured values to target values for one channel (R, G, or B).
    Used for per-channel correction that handles both color cast and
    luminance adjustment in a single step.

    Attributes:
        channel: Which channel ("R", "G", "B")
        points: List of (measured, target) pairs, sorted by measured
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
class CorrectionInput:
    """Minimal input for computing color correction.

    This is the clean interface between detection and correction.
    Tone points are guaranteed to be sorted by measured luminance,
    ensuring the tone curve is monotonically increasing.

    Attributes:
        white_rgb: Measured RGB of the white patch (for white balance)
        tone_points: Tone curve points, sorted by measured luminance (2 or 3 points)
        orientation: The detected orientation (for diagnostics)
        ambiguous_brightness: True if 2-point fallback was used due to
            white measuring darker than off-white
    """

    white_rgb: tuple[int, int, int]
    tone_points: list[ToneCurvePoint]
    orientation: OrientationResult
    ambiguous_brightness: bool = False

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "white_rgb": list(self.white_rgb),
            "tone_points": [p.to_dict() for p in self.tone_points],
            "orientation": self.orientation.to_dict(),
            "ambiguous_brightness": self.ambiguous_brightness,
        }


# ============================================================================
# Legacy/Diagnostic Data Structures
# ============================================================================


@dataclass
class PatchSamples:
    """Extended sampling data for a single patch region.

    Used for gradient estimation by sampling left/center/right strips.

    Attributes:
        left_rgb: Left strip mean RGB (leftmost 20% of patch)
        center_rgb: Center region mean RGB (middle 60%)
        right_rgb: Right strip mean RGB (rightmost 20% of patch)
        patch_index: Which patch (0=LEFT, 1=MIDDLE, 2=RIGHT)
        center_x: X coordinate of patch center in card space
    """

    left_rgb: tuple[int, int, int]
    center_rgb: tuple[int, int, int]
    right_rgb: tuple[int, int, int]
    patch_index: int
    center_x: float

    @property
    def gradient(self) -> float:
        """Brightness change per pixel within this patch (left-to-right)."""
        left_brightness = np.mean(self.left_rgb)
        right_brightness = np.mean(self.right_rgb)
        # Approximate distance between strip centers (60% of patch width)
        patch_width = 800 // 3  # ~267 pixels
        strip_distance = patch_width * 0.6
        if strip_distance == 0:
            return 0.0
        return (left_brightness - right_brightness) / strip_distance


@dataclass
class GradientInfo:
    """Estimated illumination gradient across card.

    Attributes:
        slope: Brightness change per pixel (positive = left brighter)
        confidence: Agreement between patch gradients (0-1, higher = more consistent)
    """

    slope: float
    confidence: float

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "slope": round(self.slope, 4),
            "confidence": round(self.confidence, 3),
        }


@dataclass
class PatchMeasurement:
    """Measured RGB values for a reference patch.

    Used for diagnostics and reporting. Links identity (name) to position
    and measurement.

    Attributes:
        name: Patch identifier ("platinum", "off_white", "white")
        card_position: Position on card ("left", "middle", "right")
        expected_rgb: Target RGB values (0-255)
        measured_rgb: Actual measured RGB values (0-255)
        bbox: Bounding box in card space (x, y, width, height)
    """

    name: str
    card_position: Position
    expected_rgb: tuple[int, int, int]
    measured_rgb: tuple[int, int, int]
    bbox: tuple[int, int, int, int] = (0, 0, 0, 0)

    def color_difference(self) -> float:
        """Calculate Euclidean distance between expected and measured RGB."""
        return float(np.sqrt(sum((e - m) ** 2 for e, m in zip(self.expected_rgb, self.measured_rgb))))

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "name": self.name,
            "card_position": self.card_position,
            "expected": list(self.expected_rgb),
            "measured": list(self.measured_rgb),
            "bbox": list(self.bbox),
            "color_difference": round(self.color_difference(), 2),
        }


@dataclass
class DetectionResult:
    """Result of card detection in an image.

    Attributes:
        success: Whether detection succeeded
        card_corners: Four corners in image space [(x,y), ...] or None
        confidence: Detection confidence score (0-1)
        error: Error message if detection failed
        debug_images: Optional dict of intermediate images for debugging
    """

    success: bool
    card_corners: Optional[list[tuple[int, int]]] = None
    confidence: float = 0.0
    error: Optional[str] = None
    debug_images: Optional[dict[str, NDArray[np.uint8]]] = None

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "success": self.success,
            "card_corners": self.card_corners,
            "confidence": round(self.confidence, 3),
            "error": self.error,
        }


@dataclass
class CorrectionParams:
    """Computed correction parameters.

    Attributes:
        white_balance_factors: Per-channel multipliers (R, G, B) - INFORMATIONAL ONLY
            Computed for diagnostics but not applied separately.
            The per-channel curves absorb the white balance correction.
        channel_curves: Per-channel tone curves (R, G, B) - PRIMARY CORRECTION
            Each channel has its own LUT mapping measured to target values.
        tone_curve: DEPRECATED - kept for backward compatibility
        color_cast: Detected cast direction ("warm", "cool", or None)
        warnings: List of anomaly warnings
    """

    white_balance_factors: tuple[float, float, float]  # Informational only
    channel_curves: dict[str, ChannelCurve] = field(default_factory=dict)
    tone_curve: list[tuple[int, int]] = field(default_factory=list)  # Deprecated
    color_cast: Optional[str] = None
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "white_balance": [round(f, 4) for f in self.white_balance_factors],
            "channel_curves": {k: v.to_dict() for k, v in self.channel_curves.items()},
            "tone_curve": self.tone_curve,  # Deprecated
            "color_cast": self.color_cast,
            "warnings": self.warnings,
        }


@dataclass
class CalibrationResult:
    """Full result of calibration pipeline.

    Attributes:
        success: Whether calibration succeeded
        normalized_image: Corrected image as numpy array (sRGB uint8) or None
        detection: Detection result
        patches: List of patch measurements
        correction: Correction parameters applied (or None if failed)
        error: Error code if failed
        details: Human-readable explanation
    """

    success: bool
    normalized_image: Optional[NDArray[np.uint8]] = None
    detection: Optional[DetectionResult] = None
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


# Reference patch definitions
REFERENCE_PATCHES = {
    "platinum": (179, 179, 179),
    "off_white": (242, 242, 242),
    "white": (255, 255, 255),
}
