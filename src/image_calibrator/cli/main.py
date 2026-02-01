"""Command-line interface for image_calibrator.

Usage:
    image-calibrator <image_path> [options]

Options:
    -o, --output PATH   Save normalized image to PATH
    --json              Output result as JSON (to stdout)
    --debug             Save debug visualization alongside output
    --quiet             Suppress progress output
"""

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Normalize images using a reference color card",
        prog="image-calibrator",
    )
    parser.add_argument(
        "image_path",
        type=Path,
        help="Path to image file",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Save normalized image to PATH",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output result as JSON (to stdout)",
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

    # TODO: Implement CLI logic in Phase 3
    print(f"Image Calibrator - Phase 1 (Validation)")
    print(f"Input: {args.image_path}")
    print("CLI not yet implemented. Use the Python API or notebook for now.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
