"""Image Calibrator - Normalize images using a reference color card.

This library provides tools to detect a reference color card in images
and apply color correction to normalize lighting and color temperature.

Uses ArUco markers for robust card detection and 5-point per-channel
LUT correction for accurate color normalization.
"""

from image_calibrator.calibrate import calibrate, calibrate_file, save_result
from image_calibrator.errors import (
    AmbiguousDetectionError,
    CalibrationError,
    CardNotFoundError,
    LightingAnomalyError,
)
from image_calibrator.models import (
    CalibrationResult,
    CardDetection,
    ChannelCurve,
    CorrectionParams,
    MarkerDetection,
    PatchMeasurement,
    NEUTRAL_PATCHES,
    COLOR_PATCHES,
    REFERENCE_PATCHES,
)

__all__ = [
    # Main API
    "calibrate",
    "calibrate_file",
    "save_result",
    # Detection
    "CardDetection",
    "MarkerDetection",
    # Correction
    "ChannelCurve",
    "CorrectionParams",
    "PatchMeasurement",
    # Pipeline
    "CalibrationResult",
    # Reference values
    "NEUTRAL_PATCHES",
    "COLOR_PATCHES",
    "REFERENCE_PATCHES",
    # Errors
    "CalibrationError",
    "CardNotFoundError",
    "AmbiguousDetectionError",
    "LightingAnomalyError",
]

__version__ = "0.2.0"
