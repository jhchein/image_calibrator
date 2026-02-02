"""Command-line interface for image_calibrator.

Usage:
    image-calibrator <image_path> [options]

Options:
    -o, --output PATH   Save normalized image to PATH (default: <stem>_calibrated.<ext>)
    --json              Output CalibrationResult as JSON to stdout
    --debug             Save debug visualization alongside output
    --quiet             Suppress progress output
"""

import argparse
import json
import logging
import sys
from pathlib import Path

import cv2

from ..calibrate import calibrate_file, save_result
from ..errors import CalibrationError
from .debug import draw_debug_overlay

logger = logging.getLogger(__name__)


def _configure_logging(quiet: bool) -> None:
    """Configure logging based on quiet flag."""
    level = logging.WARNING if quiet else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(message)s",
        stream=sys.stderr,
    )


def _get_output_path(input_path: Path, output_arg: Path | None) -> Path:
    """Compute output path from input path and --output argument."""
    if output_arg is not None:
        return output_arg

    stem = input_path.stem
    suffix = input_path.suffix or ".jpg"
    return input_path.parent / f"{stem}_calibrated{suffix}"


def _get_debug_path(output_path: Path) -> Path:
    """Compute debug visualization path from output path."""
    return output_path.parent / f"{output_path.stem}_debug{output_path.suffix}"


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
        "image_path",
        type=Path,
        help="Path to input image",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Save normalized image to PATH (default: <stem>_calibrated.<ext>)",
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

    input_path: Path = args.image_path
    output_path = _get_output_path(input_path, args.output)

    # Validate input exists
    if not input_path.exists():
        logger.error(f"Input file not found: {input_path}")
        return 2

    # Run calibration
    try:
        result = calibrate_file(input_path)
    except (FileNotFoundError, CalibrationError) as e:
        logger.error(f"Calibration error: {e}")
        return 2
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        return 2

    # Output JSON if requested
    if args.json_output:
        print(json.dumps(result.to_dict(), indent=2))

    # Handle calibration failure
    if not result.success:
        logger.error(f"Calibration failed: {result.error}")
        if result.details:
            logger.error(f"  {result.details}")

        # Still save debug if requested (to diagnose detection)
        if args.debug:
            _save_debug_image(input_path, result, output_path)

        return 1

    # Save calibrated image
    if not save_result(result, output_path):
        logger.error(f"Failed to save output to {output_path}")
        return 2

    if not args.quiet:
        logger.info(f"Saved calibrated image: {output_path}")

    # Save debug visualization if requested
    if args.debug:
        _save_debug_image(input_path, result, output_path)

    return 0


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
