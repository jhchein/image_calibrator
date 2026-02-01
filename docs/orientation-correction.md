# Orientation Correction Design (Option B)

## Problem Statement

The reference color card can be photographed upside-down (180° rotation). Geometric corner detection cannot distinguish orientation because rectangles have rotational symmetry.

**Consequence**: Patches are sampled at fixed positions (LEFT, MIDDLE, RIGHT) but labeled with wrong identities:

```
Card Right-Side-Up:           Card Upside-Down:
┌──────────┬──────────┬──────────┐    ┌──────────┬──────────┬──────────┐
│ Platinum │ Off-White│  White   │    │  White   │ Off-White│ Platinum │
│  (179)   │  (242)   │  (255)   │    │  (255)   │  (242)   │  (179)   │
│ LEFT     │ MIDDLE   │ RIGHT    │    │ LEFT     │ MIDDLE   │ RIGHT    │
└──────────┴──────────┴──────────┘    └──────────┴──────────┴──────────┘

Old Logic:                        Problem:
  LEFT → label "platinum"           LEFT contains White, mislabeled "platinum"
  RIGHT → label "white"             RIGHT contains Platinum, mislabeled "white"
```

---

## Solution: Separate Measurement from Identification

### Core Insight

**The bug**: `sample_patches()` hardcodes labels to positions

**The fix**: Measure positions first, then assign labels based on brightness

### Full Orientation Handling

The system handles all four possible card orientations:

| Orientation         | Handled by                    | Mechanism                   |
| ------------------- | ----------------------------- | --------------------------- |
| Landscape (0°)      | `detect_card()`               | Direct detection            |
| Portrait (90°/270°) | `detect_card_with_rotation()` | Tries rotated image         |
| Upside-down (180°)  | `assign_patch_labels()`       | Brightness-based relabeling |

### Architecture

```
┌─────────────────────────────────────┐
│ detect_card_with_rotation()         │
│ Tries: original → rotated 90°       │
│ Returns: (detection, image_to_use)  │
└─────────────────────────────────────┘
              ↓
┌─────────────────────────────────────┐
│ extract_card(image_to_use, corners) │
│ Perspective transform → 800×566     │
└─────────────────────────────────────┘
              ↓
┌─────────────────────────────────────┐
│ sample_patches()                    │
│ Samples: LEFT, MIDDLE, RIGHT        │
│ Returns: List of RGB measurements   │
│ NO semantic labels yet              │
└─────────────────────────────────────┘
              ↓
     [(237,220,200), (238,221,202), (220,202,180)]
              ↓
┌─────────────────────────────────────┐
│ assign_patch_labels()               │
│ 1. Check brightness order           │
│ 2. Assign correct identity          │
│ 3. Create PatchMeasurement objects  │
└─────────────────────────────────────┘
              ↓
  [Pt_patch, OW_patch, W_patch] (correctly labeled)
```

---

## Implementation Contracts

### Function: `sample_patches()`

**Purpose**: Extract RGB measurements from three regions (no labeling)

**Signature**:

```python
def sample_patches(
    card_image: NDArray[np.uint8],
    debug: bool = False,
) -> tuple[list[tuple[int, int, int]], Optional[NDArray]]:
    """Sample RGB values from three regions.

    Args:
        card_image: Perspective-corrected card (800×566, BGR)
        debug: If True, return visualization

    Returns:
        (measurements, debug_image)
        - measurements: [(r,g,b), (r,g,b), (r,g,b)] for LEFT, MIDDLE, RIGHT
        - debug_image: Optional visualization of sampling regions
    """
```

**Logic**:

```python
# Divide card into thirds
third_width = 800 // 3  # ~267 pixels each

# Sample center 70% of each region
for idx in [0, 1, 2]:  # LEFT, MIDDLE, RIGHT
    x_start = idx * third_width + margin
    x_end = (idx + 1) * third_width - margin
    region = card_image[y_start:y_end, x_start:x_end]
    mean_rgb = region.mean(axis=(0,1))  # BGR → (b,g,r)
    measurements.append((int(mean_rgb[2]), int(mean_rgb[1]), int(mean_rgb[0])))  # RGB
```

**Returns**: Position-indexed measurements (NO semantic labels)

---

### Function: `assign_patch_labels()`

**Purpose**: Assign semantic identities based on brightness order

**Signature**:

```python
def assign_patch_labels(
    measurements: list[tuple[int, int, int]],
) -> list[PatchMeasurement]:
    """Assign semantic labels to measurements based on brightness.

    Args:
        measurements: [(r,g,b), (r,g,b), (r,g,b)] for LEFT, MIDDLE, RIGHT

    Returns:
        [Platinum_patch, OffWhite_patch, White_patch] with correct labels

    Raises:
        CalibrationError: If brightness order is ambiguous
    """
```

**Logic**:

```python
# Expected brightness order: Pt(179) < OW(242) < W(255)
brightnesses = [np.mean(rgb) for rgb in measurements]

if brightnesses[0] < brightnesses[1] < brightnesses[2]:
    # Correct orientation: LEFT=Pt, MIDDLE=OW, RIGHT=W
    identities = ["platinum", "off_white", "white"]

elif brightnesses[0] > brightnesses[1] > brightnesses[2]:
    # Flipped orientation: LEFT=W, MIDDLE=OW, RIGHT=Pt
    identities = ["white", "off_white", "platinum"]

else:
    # Ambiguous: non-monotonic or too similar
    raise CalibrationError(
        message="Ambiguous patch brightness order",
        details=f"Brightnesses: {brightnesses} — check lighting"
    )

# Create PatchMeasurement objects with correct labels
patches = [
    PatchMeasurement(
        name=identities[i],
        expected_rgb=REFERENCE_PATCHES[identities[i]],
        measured_rgb=measurements[i],
        position=positions[i]
    )
    for i in range(3)
]

# Sort to canonical order: [Pt, OW, W]
order = {"platinum": 0, "off_white": 1, "white": 2}
patches.sort(key=lambda p: order[p.name])

return patches
```

**Why this works**:

- Brightness order reveals true identity
- No re-extraction needed (just relabeling)
- Simple, fast, correct

---

## Updated Pipeline

```python
def calibrate(image: NDArray) -> CalibrationResult:
    # 1. Detect and extract card
    detection = detect_card(image)
    card_image = extract_card(image, detection.card_corners)

    # 2. Sample positions (no labels yet)
    measurements, _ = sample_patches(card_image)

    # 3. Assign correct labels based on brightness
    patches = assign_patch_labels(measurements)  # Handles orientation automatically

    # 4. Compute and apply correction
    correction = compute_correction(patches)
    normalized = apply_correction(image, correction)

    return CalibrationResult(success=True, normalized_image=normalized, ...)
```

---

## Removed Components

### ❌ `validate_patch_order()` - DELETED

- Redundant with `assign_patch_labels()`
- Merged functionality into assignment logic

### ❌ `flip_corners_180()` - DELETED

- Not needed (we never re-extract)
- Orientation handled by relabeling, not corner flipping

---

## Edge Cases

**Severe overexposure**: All patches → 255 (clipped white)

- Brightnesses too similar → ambiguous error
- User must re-photograph with better lighting

**Severe underexposure**: All patches → 0 (clipped black)

- Brightnesses too similar → ambiguous error
- User must re-photograph with better lighting

**Extreme color cast**: May compress brightness range

- Relative order usually preserved
- If order breaks → ambiguous error

---

## Phase 1 Scope

✅ Handle 180° rotation deterministically
✅ Simple relabeling (no re-extraction)
✅ Clear error for ambiguous cases

❌ 90° rotation (deferred to Phase 2)
❌ Multiple rotation attempts
❌ Automatic brightness/contrast adjustment
