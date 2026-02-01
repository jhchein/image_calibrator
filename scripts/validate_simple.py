#!/usr/bin/env python3
"""Validate the refactored pipeline with real images (ASCII only)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import cv2
import numpy as np

from image_calibrator.calibrate import calibrate_file
from image_calibrator.correction import apply_correction, compute_correction
from image_calibrator.detection import (
    build_correction_input,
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

    image = cv2.imread(str(image_path))
    if image is None:
        print("  [FAIL] Could not load image")
        return False

    detection, image_for_extraction = detect_card_with_rotation(image, debug=False)
    if not detection.success:
        print(f"  [FAIL] Detection: {detection.error}")
        return False
    if verbose:
        print(f"  [OK] Card detected (confidence: {detection.confidence:.3f})")

    card_image = extract_card(image_for_extraction, detection.card_corners)
    if verbose:
        print(f"  [OK] Card extracted ({card_image.shape[1]}x{card_image.shape[0]})")

    samples, _ = sample_card(card_image, debug=False)
    if verbose:
        print("  [OK] Samples:")
        for s in samples.as_list():
            print(f"      {s.position}: {s.rgb} (brightness: {s.brightness:.1f})")

    try:
        orientation = detect_orientation(samples)
        if verbose:
            print(f"  [OK] Orientation: {'flipped' if orientation.flipped_180 else 'correct'}")
    except CalibrationError as e:
        print(f"  [FAIL] Orientation: {e}")
        return False

    try:
        correction_input = build_correction_input(samples, orientation)
        if verbose:
            print(f"  [OK] Correction input: {len(correction_input.tone_points)} tone points")
            print(f"      Ambiguous brightness: {correction_input.ambiguous_brightness}")
            for tp in correction_input.tone_points:
                print(f"        {tp.source}: {tp.measured} -> {tp.target}")
    except CalibrationError as e:
        print(f"  [FAIL] Correction input: {e}")
        return False

    correction = compute_correction(correction_input)
    if verbose:
        print("  [OK] Correction computed")
        print(f"      WB: {tuple(f'{x:.3f}' for x in correction.white_balance_factors)}")
        print(f"      Warnings: {correction.warnings}")
        print(f"      Tone curve: {correction.tone_curve}")

    # Verify monotonicity
    inputs = [p[0] for p in correction.tone_curve]
    outputs = [p[1] for p in correction.tone_curve]
    mono_in = all(inputs[i] <= inputs[i + 1] for i in range(len(inputs) - 1))
    mono_out = all(outputs[i] <= outputs[i + 1] for i in range(len(outputs) - 1))
    if verbose:
        print(f"      Monotonic (in/out): {mono_in}/{mono_out}")

    if not (mono_in and mono_out):
        print("  [FAIL] Non-monotonic tone curve!")
        return False

    corrected = apply_correction(image, correction)

    # Sample corrected card to verify values
    corrected_card = apply_correction(card_image, correction)
    h, w = corrected_card.shape[:2]
    third = w // 3
    margin = int(third * 0.15)

    if verbose:
        print("  [OK] Corrected patch values:")
        positions = ["left", "middle", "right"]
        for i, pos in enumerate(positions):
            x1 = i * third + margin
            x2 = (i + 1) * third - margin
            y1 = int(h * 0.15)
            y2 = int(h * 0.85)
            region = corrected_card[y1:y2, x1:x2]
            mean_bgr = np.mean(region, axis=(0, 1))
            mean_rgb = (int(mean_bgr[2]), int(mean_bgr[1]), int(mean_bgr[0]))
            print(f"      {pos}: {mean_rgb}")

    print("  [PASS]")
    return True


def main():
    samples_dir = Path(__file__).parent.parent / "samples"
    sample_files = sorted(samples_dir.glob("*.jpg"))

    if not sample_files:
        print("No sample images found")
        return 1

    # Test first image in detail
    validate_single_image(sample_files[0], verbose=True)

    # Quick batch test
    print(f"\n{'=' * 60}")
    print(f"Batch test: {len(sample_files)} images")
    print("=" * 60)

    passed = 0
    failed = 0
    for img_path in sample_files:
        result = calibrate_file(img_path)
        if result.success:
            # Check monotonicity
            if result.correction:
                inputs = [p[0] for p in result.correction.tone_curve]
                outputs = [p[1] for p in result.correction.tone_curve]
                mono = all(inputs[i] <= inputs[i + 1] for i in range(len(inputs) - 1))
                mono &= all(outputs[i] <= outputs[i + 1] for i in range(len(outputs) - 1))
                if mono:
                    passed += 1
                else:
                    print(f"  [FAIL] {img_path.name}: non-monotonic curve")
                    failed += 1
            else:
                passed += 1
        else:
            failed += 1

    print(f"\nResults: {passed}/{len(sample_files)} passed, {failed} failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
