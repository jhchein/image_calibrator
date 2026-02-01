"""Image Calibrator - Normalize images using a reference color card.

This library provides tools to detect a reference color card in images
and apply color correction to normalize lighting and color temperature.
"""

from image_calibrator.calibrate import calibrate, calibrate_file
from image_calibrator.errors import AmbiguousDetectionError, CalibrationError, CardNotFoundError, LightingAnomalyError
from image_calibrator.models import (
    CalibrationResult,
    CardSamples,
    CorrectionInput,
    CorrectionParams,
    DetectionResult,
    GradientInfo,
    OrientationResult,
    PatchMeasurement,
    PositionalSample,
    ToneCurvePoint,
)

__all__ = [
    # Main API
    "calibrate",
    "calibrate_file",
    # Data classes - Core
    "CalibrationResult",
    "CorrectionParams",
    "DetectionResult",
    "PatchMeasurement",
    # Data classes - Clean API
    "CardSamples",
    "CorrectionInput",
    "GradientInfo",
    "OrientationResult",
    "PositionalSample",
    "ToneCurvePoint",
    # Errors
    "CalibrationError",
    "CardNotFoundError",
    "AmbiguousDetectionError",
    "LightingAnomalyError",
]

__version__ = "0.1.0"
