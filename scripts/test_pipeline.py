#!/usr/bin/env python3
"""Integration test script for the refactored calibration pipeline.

Tests the full pipeline with a synthetic card image to validate:
1. sample_card() correctly samples positions
2. detect_orientation() correctly identifies orientation
3. build_correction_input() creates monotonic tone curve
4. compute_correction() generates valid correction params
5. apply_correction() applies the correction without artifacts

Run with: uv run python scripts/test_pipeline.py
"""

import sys
from pathlib import Path

import numpy as np

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from image_calibrator.correction import apply_correction, compute_correction
from image_calibrator.detection import build_correction_input, build_patch_diagnostics, detect_orientation, sample_card


def create_synthetic_card(orientation: str = "correct", color_cast: str = "none") -> np.ndarray:
    """Create a synthetic calibration card image.

    Args:
        orientation: "correct" (Pt on left) or "flipped" (Pt on right)
        color_cast: "none", "warm", or "cool"

    Returns:
        800x566 BGR card image
    """
    card = np.zeros((566, 800, 3), dtype=np.uint8)

    # Base values (neutral gray)
    platinum = np.array([179, 179, 179])
    off_white = np.array([242, 242, 242])
    white = np.array([255, 255, 255])

    # Apply color cast
    if color_cast == "warm":
        # Warm = more red/yellow, less blue
        platinum = np.array([160, 175, 195])  # BGR: less B, more R
        off_white = np.array([220, 235, 250])
        white = np.array([235, 248, 255])
    elif color_cast == "cool":
        # Cool = more blue, less red
        platinum = np.array([195, 175, 160])  # BGR: more B, less R
        off_white = np.array([250, 235, 220])
        white = np.array([255, 248, 235])

    # Assign to positions based on orientation
    if orientation == "correct":
        # Platinum on left
        left, middle, right = platinum, off_white, white
    else:
        # Platinum on right (flipped 180°)
        left, middle, right = white, off_white, platinum

    # Fill regions
    card[:, :267] = left
    card[:, 267:534] = middle
    card[:, 534:] = right

    return card


def test_sampling():
    """Test that sample_card correctly samples the three regions."""
    print("=" * 60)
    print("TEST: sample_card()")
    print("=" * 60)

    card = create_synthetic_card(orientation="correct", color_cast="none")
    samples, debug_img = sample_card(card, debug=True)

    print(f"Left:   {samples.left.rgb} (brightness: {samples.left.brightness:.1f})")
    print(f"Middle: {samples.middle.rgb} (brightness: {samples.middle.brightness:.1f})")
    print(f"Right:  {samples.right.rgb} (brightness: {samples.right.brightness:.1f})")
    print(f"Gradient: slope={samples.gradient.slope:.4f}, confidence={samples.gradient.confidence:.2f}")

    # Verify
    assert samples.left.brightness < samples.middle.brightness < samples.right.brightness, (
        "Brightness should be ascending for correct orientation"
    )
    print("✓ Brightness order correct")

    # Verify RGB values are close to expected
    assert abs(samples.left.brightness - 179) < 10, f"Left should be ~179, got {samples.left.brightness}"
    assert abs(samples.middle.brightness - 242) < 10, f"Middle should be ~242, got {samples.middle.brightness}"
    assert abs(samples.right.brightness - 255) < 10, f"Right should be ~255, got {samples.right.brightness}"
    print("✓ Brightness values match expected")
    print()


def test_orientation_detection():
    """Test orientation detection for both correct and flipped cards."""
    print("=" * 60)
    print("TEST: detect_orientation()")
    print("=" * 60)

    # Test correct orientation
    card = create_synthetic_card(orientation="correct")
    samples, _ = sample_card(card)
    orientation = detect_orientation(samples)

    print("Correct orientation card:")
    print(f"  flipped_180: {orientation.flipped_180}")
    print(f"  platinum_position: {orientation.platinum_position}")
    print(f"  confidence: {orientation.confidence:.3f}")

    assert orientation.flipped_180 is False, "Should detect as NOT flipped"
    assert orientation.platinum_position == "left", "Platinum should be on left"
    print("  ✓ Correctly detected as upright")

    # Test flipped orientation
    card = create_synthetic_card(orientation="flipped")
    samples, _ = sample_card(card)
    orientation = detect_orientation(samples)

    print("\nFlipped orientation card:")
    print(f"  flipped_180: {orientation.flipped_180}")
    print(f"  platinum_position: {orientation.platinum_position}")
    print(f"  confidence: {orientation.confidence:.3f}")

    assert orientation.flipped_180 is True, "Should detect as flipped"
    assert orientation.platinum_position == "right", "Platinum should be on right"
    print("  ✓ Correctly detected as flipped 180°")
    print()


def test_correction_input_monotonicity():
    """Test that build_correction_input creates monotonic tone curve."""
    print("=" * 60)
    print("TEST: build_correction_input() monotonicity")
    print("=" * 60)

    # Create card with warm color cast (could cause non-monotonic if not handled)
    card = create_synthetic_card(orientation="correct", color_cast="warm")
    samples, _ = sample_card(card)
    orientation = detect_orientation(samples)
    correction_input = build_correction_input(samples, orientation)

    print(f"White RGB: {correction_input.white_rgb}")
    print("Tone curve points:")
    for p in correction_input.tone_points:
        print(f"  {p.source}: measured={p.measured} → target={p.target}")

    # Verify monotonicity
    prev_measured = -1
    prev_target = -1
    for p in correction_input.tone_points:
        assert p.measured >= prev_measured, f"Measured values not monotonic: {p.measured} < {prev_measured}"
        assert p.target >= prev_target, f"Target values not monotonic: {p.target} < {prev_target}"
        prev_measured = p.measured
        prev_target = p.target

    print("✓ Tone curve is monotonically increasing")
    print()


def test_white_balance():
    """Test white balance correction for warm color cast."""
    print("=" * 60)
    print("TEST: White balance correction")
    print("=" * 60)

    card = create_synthetic_card(orientation="correct", color_cast="warm")
    samples, _ = sample_card(card)
    orientation = detect_orientation(samples)
    correction_input = build_correction_input(samples, orientation)
    correction = compute_correction(correction_input)

    print(
        f"White balance factors: R={correction.white_balance_factors[0]:.4f}, "
        f"G={correction.white_balance_factors[1]:.4f}, B={correction.white_balance_factors[2]:.4f}"
    )
    print(f"Color cast detected: {correction.color_cast}")

    # For warm cast, blue factor should be highest (needs boost)
    r, g, b = correction.white_balance_factors
    assert b > g > r, f"For warm cast, should have B > G > R factors, got R={r:.4f}, G={g:.4f}, B={b:.4f}"
    print("✓ White balance correctly compensates for warm cast (B > G > R)")
    print()


def test_full_pipeline():
    """Test full calibration pipeline end-to-end."""
    print("=" * 60)
    print("TEST: Full calibration pipeline")
    print("=" * 60)

    # Create a full image with a card in it
    # For this test, we'll just use a card-sized image
    card = create_synthetic_card(orientation="flipped", color_cast="warm")

    # The calibrate() function expects to detect the card first,
    # so we'll test the components directly
    samples, _ = sample_card(card)
    orientation = detect_orientation(samples)
    correction_input = build_correction_input(samples, orientation)
    patches = build_patch_diagnostics(samples, orientation)
    correction = compute_correction(correction_input)
    corrected = apply_correction(card, correction)

    print(f"Orientation: {'flipped 180°' if orientation.flipped_180 else 'correct'}")
    print("Patches assigned:")
    for p in patches:
        print(f"  {p.name} @ {p.card_position}: measured={p.measured_rgb}, diff={p.color_difference():.1f}")

    print("\nCorrection applied:")
    print(f"  White balance: {tuple(f'{x:.4f}' for x in correction.white_balance_factors)}")
    print(f"  Tone curve points: {len(correction.tone_curve)}")

    # Verify corrected card looks reasonable
    # Sample the middle of each region in the corrected image
    left_corrected = corrected[283, 133]  # Middle of left region
    middle_corrected = corrected[283, 400]  # Middle of middle region
    right_corrected = corrected[283, 667]  # Middle of right region

    print("\nCorrected values (BGR):")
    print(f"  Left:   {left_corrected}")
    print(f"  Middle: {middle_corrected}")
    print(f"  Right:  {right_corrected}")

    # For a flipped card:
    # - Left was White, should still be brightest (but corrected)
    # - Right was Platinum, should still be darkest (but corrected)
    left_brightness = np.mean(left_corrected)
    right_brightness = np.mean(right_corrected)

    print(f"\n  Left brightness: {left_brightness:.1f}")
    print(f"  Right brightness: {right_brightness:.1f}")

    # The correction shouldn't invert the brightness order
    # (we fixed the non-monotonic tone curve bug)
    assert left_brightness > right_brightness, (
        "Left (White) should still be brighter than Right (Platinum) after correction"
    )
    print("✓ Brightness order preserved after correction")

    # Check no extreme clipping
    assert np.min(corrected) >= 0, "Negative values in corrected image"
    assert np.max(corrected) <= 255, "Overflow in corrected image"
    print("✓ No clipping or overflow")

    print()


def main():
    """Run all tests."""
    print("\n" + "=" * 60)
    print("Image Calibrator - Refactored API Integration Tests")
    print("=" * 60 + "\n")

    test_sampling()
    test_orientation_detection()
    test_correction_input_monotonicity()
    test_white_balance()
    test_full_pipeline()

    print("=" * 60)
    print("ALL TESTS PASSED ✓")
    print("=" * 60)


if __name__ == "__main__":
    main()
