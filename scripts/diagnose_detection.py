#!/usr/bin/env python3
"""Detection diagnostic script.

Generates file-based diagnostic output for analyzing detection failures.
Writes debug images, metadata, and summary reports to output/debug/.

Usage:
    uv run python scripts/diagnose_detection.py
"""

import csv
import json
import logging
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from numpy.typing import NDArray

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from image_calibrator.calibrate import calibrate
from image_calibrator.detection import detect_card
from image_calibrator.models import DetectionResult

# Configuration
THUMBNAIL_MAX_DIM = 1200
SAMPLES_DIR = Path(__file__).parent.parent / "samples"
OUTPUT_DIR = Path(__file__).parent.parent / "output" / "debug"

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


# ============================================================================
# Data Structures
# ============================================================================


@dataclass
class AttemptResult:
    """Result of a single detection attempt (landscape or portrait)."""

    orientation: str  # "landscape" or "portrait"
    contours_found: int
    candidates_after_filter: int
    best_score: Optional[float]
    best_aspect_ratio: Optional[float]
    best_area_ratio: Optional[float]
    success: bool
    debug_images: Optional[dict[str, NDArray]]


@dataclass
class ImageDiagnostic:
    """Complete diagnostic info for one image."""

    image_name: str
    image_size: tuple[int, int]
    attempts: list[AttemptResult]
    detection_success: bool
    used_orientation: Optional[str]
    confidence: Optional[float]
    failure_reason: Optional[str]
    calibration_success: Optional[bool]
    calibration_error: Optional[str]
    warnings: Optional[list[str]]


# ============================================================================
# Detection with Diagnostics
# ============================================================================


def detect_with_diagnostics(
    image: NDArray[np.uint8],
) -> tuple[AttemptResult, DetectionResult]:
    """Run detection and extract diagnostic info.

    We need to peek inside detect_card to get candidate counts.
    This is a wrapper that captures that info.
    """
    height, width = image.shape[:2]
    image_area = height * width

    # Run detection with debug to get intermediate images
    result = detect_card(image, debug=True)

    # Count candidates by analyzing the candidates debug image
    # Since we don't have direct access to internal counts,
    # we'll extract what we can from the result
    candidates_count = 0
    contours_count = 0

    # Parse from debug images if available
    if result.debug_images:
        # Count green polygons in candidates image
        if "candidates" in result.debug_images:
            cand_img = result.debug_images["candidates"]
            # Convert to HSV to find green color
            hsv = cv2.cvtColor(cand_img, cv2.COLOR_BGR2HSV)
            # Green range
            lower_green = np.array([35, 100, 100])
            upper_green = np.array([85, 255, 255])
            mask = cv2.inRange(hsv, lower_green, upper_green)
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            candidates_count = len(contours)

        # Estimate contour count from edges
        if "edges" in result.debug_images:
            edges = result.debug_images["edges"]
            edge_contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            contours_count = len(edge_contours)

    attempt = AttemptResult(
        orientation="landscape",  # Will be set by caller
        contours_found=contours_count,
        candidates_after_filter=candidates_count,
        best_score=result.confidence if result.success else None,
        best_aspect_ratio=None,  # Not exposed currently
        best_area_ratio=None,  # Not exposed currently
        success=result.success,
        debug_images=result.debug_images,
    )

    return attempt, result


def run_detection_with_rotation(
    image: NDArray[np.uint8],
) -> tuple[list[AttemptResult], DetectionResult, NDArray[np.uint8], str]:
    """Run detection trying both orientations.

    Returns:
        (attempts, final_result, image_used, orientation_used)
    """
    attempts = []

    # Try landscape first
    attempt_land, result_land = detect_with_diagnostics(image)
    attempt_land.orientation = "landscape"
    attempts.append(attempt_land)

    if result_land.success:
        return attempts, result_land, image, "landscape"

    # Try portrait (90° rotation)
    rotated = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
    attempt_port, result_port = detect_with_diagnostics(rotated)
    attempt_port.orientation = "portrait"
    attempts.append(attempt_port)

    if result_port.success:
        return attempts, result_port, rotated, "portrait"

    # Both failed - return the landscape result
    return attempts, result_land, image, None


# ============================================================================
# Image Processing Helpers
# ============================================================================


def resize_thumbnail(image: NDArray[np.uint8], max_dim: int = THUMBNAIL_MAX_DIM) -> NDArray[np.uint8]:
    """Resize image so max dimension is at most max_dim."""
    h, w = image.shape[:2]
    if max(h, w) <= max_dim:
        return image

    scale = max_dim / max(h, w)
    new_w = int(w * scale)
    new_h = int(h * scale)
    return cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)


def save_debug_images(
    output_dir: Path,
    original: NDArray[np.uint8],
    attempts: list[AttemptResult],
    final_success: bool,
) -> None:
    """Save all debug images as thumbnails."""
    output_dir.mkdir(parents=True, exist_ok=True)

    # Save original
    thumb = resize_thumbnail(original)
    cv2.imwrite(str(output_dir / "00_original.jpg"), thumb)

    # Find the attempt that succeeded, or use the first one
    primary_attempt = None
    for attempt in attempts:
        if attempt.success:
            primary_attempt = attempt
            break
    if primary_attempt is None and attempts:
        primary_attempt = attempts[0]

    if primary_attempt and primary_attempt.debug_images:
        debug = primary_attempt.debug_images

        if "gray" in debug:
            thumb = resize_thumbnail(debug["gray"])
            cv2.imwrite(str(output_dir / "01_gray.jpg"), thumb)

        if "edges" in debug:
            thumb = resize_thumbnail(debug["edges"])
            cv2.imwrite(str(output_dir / "02_edges.jpg"), thumb)

        if "candidates" in debug:
            thumb = resize_thumbnail(debug["candidates"])
            cv2.imwrite(str(output_dir / "03_candidates.jpg"), thumb)

        if "result" in debug:
            thumb = resize_thumbnail(debug["result"])
            cv2.imwrite(str(output_dir / "04_result.jpg"), thumb)
        elif not final_success:
            # Draw X on original for failed detection
            fail_img = original.copy()
            h, w = fail_img.shape[:2]
            cv2.line(fail_img, (0, 0), (w, h), (0, 0, 255), 5)
            cv2.line(fail_img, (w, 0), (0, h), (0, 0, 255), 5)
            cv2.putText(
                fail_img,
                "DETECTION FAILED",
                (w // 4, h // 2),
                cv2.FONT_HERSHEY_SIMPLEX,
                2,
                (0, 0, 255),
                3,
            )
            thumb = resize_thumbnail(fail_img)
            cv2.imwrite(str(output_dir / "04_result.jpg"), thumb)

    # Save portrait attempt debug if it exists and is different
    for attempt in attempts:
        if attempt.orientation == "portrait" and attempt.debug_images:
            port_dir = output_dir / "portrait"
            port_dir.mkdir(exist_ok=True)
            for name, img in attempt.debug_images.items():
                if img is not None:
                    thumb = resize_thumbnail(img)
                    cv2.imwrite(str(port_dir / f"{name}.jpg"), thumb)


# ============================================================================
# Main Diagnostic Pipeline
# ============================================================================


def diagnose_image(image_path: Path) -> ImageDiagnostic:
    """Run full diagnostic on a single image."""
    logger.info(f"Processing: {image_path.name}")

    # Load image
    image = cv2.imread(str(image_path))
    if image is None:
        return ImageDiagnostic(
            image_name=image_path.name,
            image_size=(0, 0),
            attempts=[],
            detection_success=False,
            used_orientation=None,
            confidence=None,
            failure_reason="load_failed",
            calibration_success=None,
            calibration_error="Could not load image",
            warnings=None,
        )

    h, w = image.shape[:2]

    # Run detection with both orientations
    attempts, detection_result, image_used, orientation_used = run_detection_with_rotation(image)

    # Determine failure reason
    failure_reason = None
    if not detection_result.success:
        # Check if any candidates were found
        total_candidates = sum(a.candidates_after_filter for a in attempts)
        if total_candidates == 0:
            failure_reason = "no_candidates"
        else:
            failure_reason = "low_score"

    # Save debug images
    output_subdir = OUTPUT_DIR / image_path.stem
    save_debug_images(output_subdir, image, attempts, detection_result.success)

    # Run calibration if detection succeeded
    calibration_success = None
    calibration_error = None
    warnings = None

    if detection_result.success:
        try:
            cal_result = calibrate(image_used, debug=False)
            calibration_success = cal_result.success
            if not cal_result.success:
                calibration_error = cal_result.error
            if cal_result.correction and cal_result.correction.warnings:
                warnings = cal_result.correction.warnings
        except Exception as e:
            calibration_success = False
            calibration_error = str(e)

    # Build diagnostic
    diagnostic = ImageDiagnostic(
        image_name=image_path.name,
        image_size=(w, h),
        attempts=attempts,
        detection_success=detection_result.success,
        used_orientation=orientation_used,
        confidence=detection_result.confidence if detection_result.success else None,
        failure_reason=failure_reason,
        calibration_success=calibration_success,
        calibration_error=calibration_error,
        warnings=warnings,
    )

    # Save metadata JSON
    save_metadata(output_subdir, diagnostic)

    return diagnostic


def save_metadata(output_dir: Path, diagnostic: ImageDiagnostic) -> None:
    """Save diagnostic metadata as JSON."""
    metadata = {
        "image_name": diagnostic.image_name,
        "image_size": list(diagnostic.image_size),
        "attempts": [
            {
                "orientation": a.orientation,
                "contours_found": a.contours_found,
                "candidates_after_filter": a.candidates_after_filter,
                "best_score": a.best_score,
                "best_aspect_ratio": a.best_aspect_ratio,
                "best_area_ratio": a.best_area_ratio,
                "success": a.success,
            }
            for a in diagnostic.attempts
        ],
        "detection_success": diagnostic.detection_success,
        "used_orientation": diagnostic.used_orientation,
        "confidence": diagnostic.confidence,
        "failure_reason": diagnostic.failure_reason,
        "calibration_success": diagnostic.calibration_success,
        "calibration_error": diagnostic.calibration_error,
        "warnings": diagnostic.warnings,
    }

    with open(output_dir / "metadata.json", "w") as f:
        json.dump(metadata, f, indent=2)


def generate_csv(diagnostics: list[ImageDiagnostic]) -> None:
    """Generate results.csv from all diagnostics."""
    csv_path = OUTPUT_DIR / "results.csv"

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)

        # Header
        writer.writerow(
            [
                "image_name",
                "detection_success",
                "calibration_success",
                "used_orientation",
                "confidence",
                "contours_landscape",
                "candidates_landscape",
                "best_score_landscape",
                "contours_portrait",
                "candidates_portrait",
                "best_score_portrait",
                "failure_reason",
                "warnings",
            ]
        )

        # Data rows
        for d in diagnostics:
            # Extract landscape attempt
            land = next((a for a in d.attempts if a.orientation == "landscape"), None)
            port = next((a for a in d.attempts if a.orientation == "portrait"), None)

            writer.writerow(
                [
                    d.image_name,
                    d.detection_success,
                    d.calibration_success,
                    d.used_orientation or "",
                    f"{d.confidence:.3f}" if d.confidence else "",
                    land.contours_found if land else "",
                    land.candidates_after_filter if land else "",
                    f"{land.best_score:.3f}" if land and land.best_score else "",
                    port.contours_found if port else "",
                    port.candidates_after_filter if port else "",
                    f"{port.best_score:.3f}" if port and port.best_score else "",
                    d.failure_reason or "",
                    ",".join(d.warnings) if d.warnings else "",
                ]
            )

    logger.info(f"CSV saved: {csv_path}")


def generate_summary_markdown(diagnostics: list[ImageDiagnostic]) -> None:
    """Generate summary.md with inline thumbnails."""
    md_path = OUTPUT_DIR / "summary.md"

    # Categorize
    successes = [d for d in diagnostics if d.calibration_success]
    warnings = [d for d in diagnostics if d.detection_success and not d.calibration_success]
    noisy = [d for d in diagnostics if d.detection_success and d.warnings]
    failed = [d for d in diagnostics if not d.detection_success]

    # Count failure reasons
    failure_reasons = {}
    for d in failed:
        reason = d.failure_reason or "unknown"
        failure_reasons[reason] = failure_reasons.get(reason, 0) + 1

    total = len(diagnostics)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    lines = [
        "# Detection Diagnostic Report",
        "",
        f"Generated: {timestamp}",
        "",
        "## Summary",
        "",
        "| Status | Count | Rate |",
        "|--------|-------|------|",
        f"| ✅ Success | {len(successes)} | {100 * len(successes) / max(total, 1):.1f}% |",
        f"| ⚠️ Noisy | {len(noisy)} | {100 * len(noisy) / max(total, 1):.1f}% |",
        f"| ❌ Failed | {len(failed)} | {100 * len(failed) / max(total, 1):.1f}% |",
        "",
        "## Failure Breakdown",
        "",
        "| Reason | Count |",
        "|--------|-------|",
    ]

    for reason, count in sorted(failure_reasons.items(), key=lambda x: -x[1]):
        lines.append(f"| {reason} | {count} |")

    lines.extend(
        [
            "",
            "---",
            "",
            "## Failed Images",
            "",
        ]
    )

    for d in failed:
        stem = Path(d.image_name).stem
        land = next((a for a in d.attempts if a.orientation == "landscape"), None)
        port = next((a for a in d.attempts if a.orientation == "portrait"), None)

        lines.extend(
            [
                f"### {d.image_name}",
                f"**Reason:** {d.failure_reason or 'unknown'}  ",
            ]
        )
        if land:
            lines.append(f"**Landscape:** {land.contours_found} contours → {land.candidates_after_filter} candidates  ")
        if port:
            lines.append(f"**Portrait:** {port.contours_found} contours → {port.candidates_after_filter} candidates  ")
        lines.extend(
            [
                "",
                "| Original | Edges | Candidates | Result |",
                "|----------|-------|------------|--------|",
                f"| ![orig]({stem}/00_original.jpg) | ![edges]({stem}/02_edges.jpg) | ![cand]({stem}/03_candidates.jpg) | ![result]({stem}/04_result.jpg) |",
                "",
                "---",
                "",
            ]
        )

    lines.extend(
        [
            "## Successful Images (with warnings)",
            "",
        ]
    )

    for d in noisy:
        stem = Path(d.image_name).stem
        lines.extend(
            [
                f"### {d.image_name}",
                f"**Warnings:** {', '.join(d.warnings) if d.warnings else 'none'}  ",
                "",
                "| Original | Result |",
                "|----------|--------|",
                f"| ![orig]({stem}/00_original.jpg) | ![result]({stem}/04_result.jpg) |",
                "",
                "---",
                "",
            ]
        )

    lines.extend(
        [
            "## Clean Successes",
            "",
            "| | | |",
            "|-|-|-|",
        ]
    )

    # Grid of thumbnails, 3 per row
    clean = [d for d in successes if not d.warnings]
    for i in range(0, len(clean), 3):
        row_items = clean[i : i + 3]
        cells = []
        for d in row_items:
            stem = Path(d.image_name).stem
            cells.append(f"![{stem}]({stem}/00_original.jpg)")
        # Pad if needed
        while len(cells) < 3:
            cells.append("")
        lines.append(f"| {cells[0]} | {cells[1]} | {cells[2]} |")

    lines.append("")

    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    logger.info(f"Summary saved: {md_path}")


def main() -> None:
    """Main entry point."""
    logger.info("=" * 60)
    logger.info("Detection Diagnostic Script")
    logger.info("=" * 60)

    # Clear output directory
    if OUTPUT_DIR.exists():
        logger.info(f"Clearing existing output: {OUTPUT_DIR}")
        shutil.rmtree(OUTPUT_DIR)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Find sample images
    image_extensions = {".jpg", ".jpeg", ".png", ".bmp", ".tiff"}
    sample_files = sorted([f for f in SAMPLES_DIR.iterdir() if f.suffix.lower() in image_extensions])

    logger.info(f"Found {len(sample_files)} sample images")

    # Process each image
    diagnostics = []
    for i, img_path in enumerate(sample_files, 1):
        logger.info(f"[{i}/{len(sample_files)}] {img_path.name}")
        try:
            diagnostic = diagnose_image(img_path)
            diagnostics.append(diagnostic)
        except Exception as e:
            logger.error(f"Error processing {img_path.name}: {e}")
            # Create minimal diagnostic for failed processing
            diagnostics.append(
                ImageDiagnostic(
                    image_name=img_path.name,
                    image_size=(0, 0),
                    attempts=[],
                    detection_success=False,
                    used_orientation=None,
                    confidence=None,
                    failure_reason="processing_error",
                    calibration_success=None,
                    calibration_error=str(e),
                    warnings=None,
                )
            )

    # Generate reports
    logger.info("Generating CSV report...")
    generate_csv(diagnostics)

    logger.info("Generating Markdown summary...")
    generate_summary_markdown(diagnostics)

    # Print summary
    successes = sum(1 for d in diagnostics if d.detection_success)
    calibrated = sum(1 for d in diagnostics if d.calibration_success)

    logger.info("=" * 60)
    logger.info("COMPLETE")
    logger.info(
        f"  Detection success: {successes}/{len(diagnostics)} ({100 * successes / max(len(diagnostics), 1):.1f}%)"
    )
    logger.info(
        f"  Calibration success: {calibrated}/{len(diagnostics)} ({100 * calibrated / max(len(diagnostics), 1):.1f}%)"
    )
    logger.info(f"  Output: {OUTPUT_DIR}")
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
