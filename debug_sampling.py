"""Debug script to visualize patch sampling for specific image."""

import sys
from pathlib import Path

import cv2
import matplotlib.pyplot as plt
import numpy as np

# Add src to path
sys.path.insert(0, str(Path("src").resolve()))

from image_calibrator.detection import detect_card, extract_card, sample_patches
from image_calibrator.models import REFERENCE_PATCHES

# Load the problematic image
img_path = Path("samples/20260111_130538.jpg")
print(f"Analyzing: {img_path}")
print("=" * 60)

image = cv2.imread(str(img_path))
print(f"Image size: {image.shape[1]}x{image.shape[0]}")

# Step 1: Detect card
detection = detect_card(image, debug=True)
print(f"\nDetection: {detection.success}")
print(f"Confidence: {detection.confidence:.3f}")

if not detection.success:
    print(f"Error: {detection.error}")
    sys.exit(1)

print("\nCard corners (ordered as TL, TR, BR, BL):")
for i, corner in enumerate(detection.card_corners):
    labels = ["Top-Left", "Top-Right", "Bottom-Right", "Bottom-Left"]
    print(f"  {labels[i]}: {corner}")

# Step 2: Extract card
card_image = extract_card(image, detection.card_corners)
print(f"\nExtracted card size: {card_image.shape[1]}x{card_image.shape[0]}")

# Step 3: Sample patches
patches, patches_debug = sample_patches(card_image, debug=True)

print("\n" + "=" * 60)
print("REFERENCE PATCHES (Expected RGB):")
print("-" * 60)
for name, rgb in REFERENCE_PATCHES.items():
    brightness = np.mean(rgb)
    print(f"{name:12} | RGB: {rgb} | Brightness: {brightness:.1f}")

print("\n" + "=" * 60)
print("MEASURED PATCHES (from sampled regions):")
print("-" * 60)
for patch in patches:
    brightness = np.mean(patch.measured_rgb)
    diff = patch.color_difference()
    print(f"{patch.name:12} | Measured: {patch.measured_rgb} | Brightness: {brightness:.1f} | Diff: {diff:.1f}")

# Expected order: Platinum < Off-White < White
brightnesses = [np.mean(p.measured_rgb) for p in patches]
print("\n" + "=" * 60)
print("BRIGHTNESS ORDERING ANALYSIS:")
print("-" * 60)
print(f"Platinum:  {brightnesses[0]:.1f}")
print(f"Off-White: {brightnesses[1]:.1f}")
print(f"White:     {brightnesses[2]:.1f}")

print("\nExpected order: Platinum < Off-White < White")
print(f"  Pt < OW: {brightnesses[0] < brightnesses[1]} ({'✓' if brightnesses[0] < brightnesses[1] else '✗'})")
print(f"  OW < W:  {brightnesses[1] < brightnesses[2]} ({'✓' if brightnesses[1] < brightnesses[2] else '✗'})")

# Visual analysis
print("\n" + "=" * 60)
print("VISUAL INTERPRETATION:")
print("-" * 60)
print("Reference patches LEFT→RIGHT should be: Platinum, Off-White, White")
print("Reference patches BRIGHTNESS should be: Darkest → Medium → Brightest")
print("\nIf measured brightnesses don't match this, either:")
print("  1. Card is upside-down (patches reversed)")
print("  2. Corners are ordered incorrectly")
print("  3. Sampling regions are wrong")

# Create visualization
fig, axes = plt.subplots(2, 2, figsize=(14, 10))

# Original image with corners
img_rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
axes[0, 0].imshow(img_rgb)
axes[0, 0].set_title("Original Image")
axes[0, 0].axis("off")

# Draw corners on original
for i, corner in enumerate(detection.card_corners):
    axes[0, 0].plot(corner[0], corner[1], "ro", markersize=10)
    axes[0, 0].text(corner[0], corner[1], str(i), color="white", fontsize=12, weight="bold")

# Extracted card
axes[0, 1].imshow(cv2.cvtColor(card_image, cv2.COLOR_BGR2RGB))
axes[0, 1].set_title("Extracted Card (800x566)")
axes[0, 1].axis("off")

# Patch sampling regions
if patches_debug is not None:
    axes[1, 0].imshow(cv2.cvtColor(patches_debug, cv2.COLOR_BGR2RGB))
    axes[1, 0].set_title("Patch Sampling Regions")
    axes[1, 0].axis("off")

# Brightness comparison
ax = axes[1, 1]
patch_names = ["Platinum", "Off-White", "White"]
expected_brightness = [np.mean(REFERENCE_PATCHES[p.lower().replace("-", "_")]) for p in patch_names]
measured_brightness = brightnesses

x = np.arange(len(patch_names))
width = 0.35

ax.bar(x - width / 2, expected_brightness, width, label="Expected", color="blue", alpha=0.7)
ax.bar(x + width / 2, measured_brightness, width, label="Measured", color="orange", alpha=0.7)

ax.set_xlabel("Patch")
ax.set_ylabel("Brightness (0-255)")
ax.set_title("Expected vs Measured Brightness")
ax.set_xticks(x)
ax.set_xticklabels(patch_names)
ax.legend()
ax.grid(axis="y", alpha=0.3)

plt.tight_layout()
plt.savefig("output/debug_sampling.png", dpi=150)
print("\nVisualization saved to: output/debug_sampling.png")
plt.show()
