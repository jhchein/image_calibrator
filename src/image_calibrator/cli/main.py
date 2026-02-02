"""Command-line interface for image_calibrator.

Usage:
    image-calibrator <path> [options]

    path can be an image file or a directory containing images.

Options:
    -o, --output PATH     Save normalized image to PATH (file mode only)
    --output-dir DIR      Output directory for batch mode (default: same as input)
    --json                Output CalibrationResult as JSON to stdout
    --debug               Save debug visualization alongside output
    --quiet               Suppress progress output
"""

import argparse
import json
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path

import cv2

from ..calibrate import calibrate_file, save_result
from ..errors import CalibrationError
from .debug import draw_debug_overlay

logger = logging.getLogger(__name__)

# Batch processing constants
IMAGE_EXTENSIONS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png"})
SKIP_SUFFIXES: tuple[str, ...] = ("_calibrated", "_debug")


@dataclass
class BatchSummary:
    """Summary of batch processing results."""

    processed: int = 0
    skipped: int = 0
    failed: int = 0
    errors: list[tuple[Path, str]] = field(default_factory=list)


def _configure_logging(quiet: bool) -> None:
    """Configure logging based on quiet flag."""
    level = logging.WARNING if quiet else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(message)s",
        stream=sys.stderr,
    )


def _is_skippable(path: Path) -> bool:
    """Check if file should be skipped (calibrated/debug output)."""
    stem = path.stem.lower()
    return any(stem.endswith(suffix) for suffix in SKIP_SUFFIXES)


def _discover_images(directory: Path) -> list[Path]:
    """Find processable images in directory, excluding skippable files.

    Args:
        directory: Directory to search

    Returns:
        List of image paths, sorted alphabetically
    """
    images = []
    for child in directory.iterdir():
        if not child.is_file():
            continue
        if child.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        if _is_skippable(child):
            continue
        images.append(child)
    return sorted(images)


def _get_output_path(input_path: Path, output_arg: Path | None) -> Path:
    """Compute output path from input path and --output argument."""
    if output_arg is not None:
        return output_arg

    stem = input_path.stem
    suffix = input_path.suffix or ".jpg"
    return input_path.parent / f"{stem}_calibrated{suffix}"


def _get_batch_output_path(input_path: Path, output_dir: Path | None) -> Path:
    """Compute output path for batch mode.

    Args:
        input_path: Input image path
        output_dir: Output directory (None = same as input)

    Returns:
        Output path with _calibrated suffix
    """
    stem = input_path.stem
    suffix = input_path.suffix or ".jpg"
    target_dir = output_dir if output_dir is not None else input_path.parent
    return target_dir / f"{stem}_calibrated{suffix}"


def _get_debug_path(output_path: Path) -> Path:
    """Compute debug visualization path from output path."""
    return output_path.parent / f"{output_path.stem}_debug{output_path.suffix}"


def _process_single(
    input_path: Path,
    output_path: Path,
    debug: bool,
    json_output: bool,
    quiet: bool,
) -> int:
    """Process a single image file.

    Returns:
        0 on success, 1 on calibration failure, 2 on error
    """
    try:
        result = calibrate_file(input_path)
    except (FileNotFoundError, CalibrationError) as e:
        logger.error(f"Calibration error: {e}")
        return 2
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        return 2

    # Output JSON if requested
    if json_output:
        print(json.dumps(result.to_dict(), indent=2))

    # Handle calibration failure
    if not result.success:
        logger.error(f"Calibration failed: {result.error}")
        if result.details:
            logger.error(f"  {result.details}")

        # Still save debug if requested (to diagnose detection)
        if debug:
            _save_debug_image(input_path, result, output_path)

        return 1

    # Save calibrated image
    if not save_result(result, output_path):
        logger.error(f"Failed to save output to {output_path}")
        return 2

    if not quiet:
        logger.info(f"Saved calibrated image: {output_path}")

    # Save debug visualization if requested
    if debug:
        _save_debug_image(input_path, result, output_path)

    return 0


def _process_batch(
    images: list[Path],
    output_dir: Path | None,
    debug: bool,
    json_output: bool,
    quiet: bool,
) -> tuple[int, BatchSummary]:
    """Process multiple images.

    Args:
        images: List of image paths to process
        output_dir: Output directory (None = same as input)
        debug: Save debug visualizations
        json_output: Output JSON for each result
        quiet: Suppress progress output

    Returns:
        Tuple of (exit_code, summary)
    """
    summary = BatchSummary()

    # Ensure output directory exists
    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)

    for input_path in images:
        output_path = _get_batch_output_path(input_path, output_dir)

        if not quiet:
            logger.info(f"Processing: {input_path.name}")

        exit_code = _process_single(
            input_path, output_path, debug, json_output, quiet=True
        )

        if exit_code == 0:
            summary.processed += 1
        else:
            summary.failed += 1
            # Get error message from last calibration attempt
            try:
                result = calibrate_file(input_path)
                error_msg = result.error or "unknown"
            except Exception as e:
                error_msg = str(e)
            summary.errors.append((input_path, error_msg))

    return (1 if summary.failed > 0 else 0, summary)


def _print_summary(summary: BatchSummary, skipped: int) -> None:
    """Print batch processing summary to stderr."""
    total = summary.processed + summary.failed + skipped
    logger.info(
        f"Batch complete: {summary.processed} processed, "
        f"{skipped} skipped, {summary.failed} failed (of {total} total)"
    )
    if summary.errors:
        logger.info("Failed:")
        for path, error in summary.errors:
            logger.info(f"  {path.name}: {error}")


def main() -> int:
    """Main CLI entry point.

    Returns:
        0 on success, 1 on calibration failure, 2 on error
    """
    parser = argparse.ArgumentParser(
        description="Normalize images using a reference color card",
        prog="image-calibrator",
    )
    parser.add_argument(
        "path",
        type=Path,
        help="Path to input image or directory",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Save normalized image to PATH (file mode only)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Output directory for batch mode (default: same as input)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Output CalibrationResult as JSON to stdout",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Save debug visualization alongside output",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress progress output",
    )

    args = parser.parse_args()
    _configure_logging(args.quiet)

    input_path: Path = args.path

    # Validate input exists
    if not input_path.exists():
        logger.error(f"Input not found: {input_path}")
        return 2

    # Directory mode (batch)
    if input_path.is_dir():
        # Validate: --output is incompatible with directory mode
        if args.output is not None:
            logger.error("--output (-o) cannot be used with directory input. Use --output-dir instead.")
            return 2

        images = _discover_images(input_path)
        if not images:
            logger.error(f"No images found in: {input_path}")
            return 2

        # Count skipped for summary
        all_files = [
            f for f in input_path.iterdir()
            if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS
        ]
        skipped = len(all_files) - len(images)

        exit_code, summary = _process_batch(
            images,
            args.output_dir,
            args.debug,
            args.json_output,
            args.quiet,
        )

        if not args.quiet:
            _print_summary(summary, skipped)

        return exit_code

    # File mode (single image)
    if args.output_dir is not None:
        logger.error("--output-dir cannot be used with file input. Use --output (-o) instead.")
        return 2

    output_path = _get_output_path(input_path, args.output)
    return _process_single(
        input_path,
        output_path,
        args.debug,
        args.json_output,
        args.quiet,
    )


def _save_debug_image(
    input_path: Path,
    result,
    output_path: Path,
) -> None:
    """Save debug visualization image."""
    debug_path = _get_debug_path(output_path)

    # Read original image for overlay
    image = cv2.imread(str(input_path))
    if image is None:
        logger.warning(f"Could not read input for debug overlay: {input_path}")
        return

    debug_image = draw_debug_overlay(image, result)
    cv2.imwrite(str(debug_path), debug_image)
    logger.info(f"Saved debug visualization: {debug_path}")


if __name__ == "__main__":
    sys.exit(main())
