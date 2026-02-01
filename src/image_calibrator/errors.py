"""Exception classes for image calibration errors."""


class CalibrationError(Exception):
    """Base class for calibration errors.

    Attributes:
        message: Human-readable error message
        details: Additional context or debugging info
        suggestions: List of possible remedies
    """

    def __init__(
        self,
        message: str,
        details: str | None = None,
        suggestions: list[str] | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.details = details
        self.suggestions = suggestions or []

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON error response."""
        return {
            "error": self.__class__.__name__,
            "message": self.message,
            "details": self.details,
            "suggestions": self.suggestions,
        }


class CardNotFoundError(CalibrationError):
    """No reference card detected in the image."""

    def __init__(
        self,
        message: str = "No reference card detected in image",
        details: str | None = None,
    ):
        super().__init__(
            message=message,
            details=details,
            suggestions=[
                "Ensure card is fully visible in frame",
                "Check for occlusion or glare",
                "Ensure sufficient contrast with background",
                "Verify card is not too small in frame (>1% of image area)",
            ],
        )


class AmbiguousDetectionError(CalibrationError):
    """Multiple card candidates found, cannot disambiguate."""

    def __init__(
        self,
        message: str = "Multiple card candidates detected",
        details: str | None = None,
        candidate_count: int = 0,
    ):
        self.candidate_count = candidate_count
        super().__init__(
            message=message,
            details=details or f"Found {candidate_count} possible cards",
            suggestions=[
                "Ensure only one card is visible in frame",
                "Remove other rectangular objects from scene",
                "Improve lighting to reduce false positives",
            ],
        )


class LightingAnomalyError(CalibrationError):
    """Lighting conditions prevent accurate calibration."""

    def __init__(
        self,
        message: str = "Lighting conditions are unsuitable for calibration",
        details: str | None = None,
        anomaly_type: str | None = None,
    ):
        self.anomaly_type = anomaly_type
        suggestions = [
            "Avoid direct light on the reference card",
            "Ensure even lighting across the card",
        ]
        if anomaly_type == "overexposed":
            suggestions.insert(0, "Reduce exposure or move away from bright light")
        elif anomaly_type == "underexposed":
            suggestions.insert(0, "Increase lighting or exposure")

        super().__init__(
            message=message,
            details=details,
            suggestions=suggestions,
        )
