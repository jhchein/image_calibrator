#!/usr/bin/env python3
"""Validate the refactored pipeline with real images."""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import cv2

from image_calibrator.calibrate import calibrate_file
from image_calibrator.correction import apply_correction, compute_correction
from image_calibrator.detection import (
    build_correction_input,
    build_patch_diagnostics,
    detect_card_with_rotation,
    detect_orientation,
    extract_card,
    sample_card,
)
from image_calibrator.errors import CalibrationError


def validate_single_image(image_path: Path, verbose: bool = True) -> bool:
    """Validate the full pipeline on a single image."""
    if verbose:
        print(f"\n{'=' * 60}")
        print(f"Testing: {image_path.name}")
        print("=" * 60)

    # Load image
    image = cv2.imread(str(image_path))
    if image is None:
        print("  [X] Failed to load image")
        return False

    # Step 1: Detect card
    detection, image_for_extraction = detect_card_with_rotation(image, debug=False)
    if not detection.success:
        print(f"  [X] Detection failed: {detection.error}")
        return False
    if verbose:
        print(f"  [OK] Card detected (confidence: {detection.confidence:.3f})")

    # Step 2: Extract card
    card_image = extract_card(image_for_extraction, detection.card_corners)
    if verbose:
        print(f"  [OK] Card extracted ({card_image.shape[1]}x{card_image.shape[0]})")

    # Step 3: Sample card
    samples, _ = sample_card(card_image, debug=False)
    if verbose:
        print("  [OK] Samples collected:")
        for s in samples.as_list():
            print(f"      {s.position}: {s.rgb} (brightness: {s.brightness:.1f})")
        print(f"    Gradient slope: {samples.gradient.slope:.4f}")

    # Step 4: Detect orientation
    try:
        orientation = detect_orientation(samples)
        if verbose:
            print(f"  [OK] Orientation: {'flipped' if orientation.flipped_180 else 'correct'}")
            print(f"      Platinum at: {orientation.platinum_position}")
            print(f"      Confidence: {orientation.confidence:.2f}")
    except CalibrationError as e:
        print(f"  [X] Orientation failed: {e}")
        return False

    # Step 5: Build correction input
    correction_input = build_correction_input(samples, orientation)
    if verbose:
        print("  [OK] Correction input built:")
        print(f"      White RGB: {correction_input.white_rgb}")
        print(f"      Tone points: {len(correction_input.tone_points)}")
        for tp in correction_input.tone_points:
            print(f"        {tp.source}: {tp.measured}→{tp.target}")

        # Verify monotonicity
        measured_vals = [tp.measured for tp in correction_input.tone_points]
        is_monotonic = all(measured_vals[i] <= measured_vals[i + 1] for i in range(len(measured_vals) - 1))
        print(f"      Monotonic: {is_monotonic}")

    # Step 6: Compute correction
    correction = compute_correction(correction_input)
    if verbose:
        print("  [OK] Correction computed:")
        print(f"      WB factors: {tuple(f'{x:.4f}' for x in correction.white_balance_factors)}")
        print(f"      Color cast: {correction.color_cast}")
        print(f"      Warnings: {correction.warnings}")

        # Verify tone curve monotonicity
        inputs = [p[0] for p in correction.tone_curve]
        outputs = [p[1] for p in correction.tone_curve]
        mono_in = all(inputs[i] <= inputs[i + 1] for i in range(len(inputs) - 1))
        mono_out = all(outputs[i] <= outputs[i + 1] for i in range(len(outputs) - 1))
        print(f"      Tone curve mono (in/out): {mono_in}/{mono_out}")

    # Step 7: Apply correction
    corrected = apply_correction(image, correction)
    if verbose:
        print("  [OK] Correction applied")

    # Step 8: Diagnostics
    patches = build_patch_diagnostics(samples, orientation)
    if verbose:
        print("  [OK] Patch diagnostics:")
        for p in patches:
            print(f"      {p.name} ({p.card_position}): measured={p.measured_rgb}, diff={p.color_difference():.1f}")

    print("  [OK] PASSED")
    return True


def validate_batch(samples_dir: Path) -> dict:
    """Validate all images in a directory."""
    image_extensions = {".jpg", ".jpeg", ".png", ".bmp", ".tiff"}
    sample_files = sorted([f for f in samples_dir.iterdir() if f.suffix.lower() in image_extensions])

    print(f"\nBatch validation: {len(sample_files)} images")
    print("=" * 60)

    results = {"passed": 0, "failed": 0, "errors": []}

    for img_path in sample_files:
        try:
            result = calibrate_file(img_path)
            if result.success:
                # Verify tone curve monotonicity
                if result.correction:
                    inputs = [p[0] for p in result.correction.tone_curve]
                    outputs = [p[1] for p in result.correction.tone_curve]
                    mono_in = all(inputs[i] <= inputs[i + 1] for i in range(len(inputs) - 1))
                    mono_out = all(outputs[i] <= outputs[i + 1] for i in range(len(outputs) - 1))
                    if not (mono_in and mono_out):
                        results["failed"] += 1
                        results["errors"].append(f"{img_path.name}: non-monotonic tone curve")
                        continue
                results["passed"] += 1
            else:
                results["failed"] += 1
                results["errors"].append(f"{img_path.name}: {result.error}")
        except Exception as e:
            results["failed"] += 1
            results["errors"].append(f"{img_path.name}: {type(e).__name__}: {e}")

    print(f"\n{'=' * 60}")
    print(f"Results: {results['passed']}/{len(sample_files)} passed")
    if results["errors"]:
        print("\nErrors:")
        for err in results["errors"][:10]:
            print(f"  - {err}")
        if len(results["errors"]) > 10:
            print(f"  ... and {len(results['errors']) - 10} more")

    return results


def main():
    samples_dir = Path(__file__).parent.parent / "samples"

    if not samples_dir.exists():
        print(f"Samples directory not found: {samples_dir}")
        return 1

    sample_files = list(samples_dir.glob("*.jpg")) + list(samples_dir.glob("*.jpeg"))
    if not sample_files:
        print("No sample images found")
        return 1

    # Test first image in detail
    validate_single_image(sample_files[0], verbose=True)

    # Batch test all images
    results = validate_batch(samples_dir)

    return 0 if results["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
