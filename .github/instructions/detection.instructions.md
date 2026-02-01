---
applyTo: ["src/image_calibrator/detection.py", "tests/test_detection.py"]
---

# Detection Module Instructions

## Purpose

Detect the reference color card in an image and extract RGB measurements from three patch positions.

## Configuration Constants

| Constant                 | Value | Rationale                                      |
| ------------------------ | ----- | ---------------------------------------------- |
| `CARD_ASPECT_RATIO`      | 1.414 | DIN A4 landscape                               |
| `ASPECT_RATIO_TOLERANCE` | 0.3   | Allow 1.1–1.7 range for perspective distortion |
| `MIN_CARD_AREA_RATIO`    | 0.01  | Card at least 1% of image area                 |
| `MAX_CARD_AREA_RATIO`    | 0.5   | Card at most 50% of image area                 |
| `CANONICAL_CARD_WIDTH`   | 800   | Output width after perspective correction      |
| `CANONICAL_CARD_HEIGHT`  | 566   | Output height (800 / 1.414)                    |
| `PATCH_MARGIN`           | 0.15  | Sample center 70% of each patch region         |

## Detection Pipeline

1. Convert to grayscale
2. Apply edge detection (Canny) or adaptive thresholding
3. Find contours
4. Filter candidates by:
   - Area: 1–50% of image area
   - Aspect ratio: 1.1 to 1.7 (loose range for perspective)
   - Rectangularity: 4-corner polygon approximation
   - Convexity: must be convex hull
5. Score candidates:
   - Prefer aspect ratio closer to 1.414
   - Prefer larger area (card likely prominent)
   - Prefer higher contrast with surroundings
6. Select best candidate (highest score)
7. Order corners: top-left, top-right, bottom-right, bottom-left
8. Perspective transform to canonical 800×566 rectangle
9. Sample patches at three fixed positions

## Reference Card Layout

After perspective correction (800×566 pixels):

```
┌──────────────┬──────────────┬──────────────┐
│              │              │              │
│   Platinum   │  Off-White   │    White     │
│   #B3B3B3    │   #F2F2F2    │   #FFFFFF    │
│   [0-266]    │  [267-533]   │  [534-800]   │
│              │              │              │
└──────────────┴──────────────┴──────────────┘
```

## Patch Sampling

### `sample_patches()` - Extract RGB Measurements

**Purpose**: Sample RGB from three positions WITHOUT assigning semantic labels

**Signature**:

```python
def sample_patches(
    card_image: NDArray[np.uint8],
    debug: bool = False,
) -> tuple[list[tuple[int, int, int]], Optional[NDArray]]:
    """Sample RGB from LEFT, MIDDLE, RIGHT regions.

    Returns:
        (measurements, debug_image)
        - measurements: [(r,g,b), (r,g,b), (r,g,b)] for positions 0,1,2
        - debug_image: Optional visualization
    """
```

**Logic**:

```python
third_width = 800 // 3  # 266 pixels each
measurements = []

for idx in [0, 1, 2]:  # LEFT, MIDDLE, RIGHT
    # Calculate region with 15% margin
    x_start = idx * third_width + margin
    x_end = (idx + 1) * third_width - margin
    y_start = margin
    y_end = height - margin

    # Extract region and compute mean
    region = card_image[y_start:y_end, x_start:x_end]
    mean_bgr = region.mean(axis=(0, 1))

    # Convert BGR → RGB
    mean_rgb = (int(mean_bgr[2]), int(mean_bgr[1]), int(mean_bgr[0]))
    measurements.append(mean_rgb)

return measurements, debug_img
```

**Critical**: Returns raw measurements indexed by position, NOT by patch name.

---

### `assign_patch_labels()` - Identify Patches by Brightness

**Purpose**: Determine which measurement corresponds to which patch using brightness order

**Signature**:

```python
def assign_patch_labels(
    measurements: list[tuple[int, int, int]],
) -> list[PatchMeasurement]:
    """Assign patch identities based on brightness order.

    Args:
        measurements: [(r,g,b), (r,g,b), (r,g,b)] for LEFT, MIDDLE, RIGHT

    Returns:
        [Pt_patch, OW_patch, W_patch] in canonical order

    Raises:
        CalibrationError: If brightness order is ambiguous
    """
```

**Logic**:

```python
# Expected reference brightnesses: Pt(179) < OW(242) < W(255)
brightnesses = [np.mean(rgb) for rgb in measurements]

if brightnesses[0] < brightnesses[1] < brightnesses[2]:
    # Correct: LEFT=Pt, MIDDLE=OW, RIGHT=W
    identities = ["platinum", "off_white", "white"]

elif brightnesses[0] > brightnesses[1] > brightnesses[2]:
    # Flipped 180°: LEFT=W, MIDDLE=OW, RIGHT=Pt
    identities = ["white", "off_white", "platinum"]
    logger.info("Card orientation: upside-down (180° rotation detected)")

else:
    # Ambiguous: non-monotonic or too similar
    raise CalibrationError(
        message="Ambiguous patch brightness order",
        details=f"Brightnesses: {brightnesses}. Check lighting conditions."
    )

# Create labeled PatchMeasurement objects
patches = []
for i, identity in enumerate(identities):
    patch = PatchMeasurement(
        name=identity,
        expected_rgb=REFERENCE_PATCHES[identity],
        measured_rgb=measurements[i],
        position=(x_coords[i], y_coords[i], widths[i], heights[i])
    )
    patches.append(patch)

# Return in canonical order: [Platinum, Off-White, White]
canonical_order = {"platinum": 0, "off_white": 1, "white": 2}
patches.sort(key=lambda p: canonical_order[p.name])

return patches
```

**Why this works**:

- Reference patches have known brightness order
- Even under lighting variations, relative order is preserved
- Descending brightness → card is upside-down → reverse label assignment
- No corner flipping or re-extraction needed

---

## Orientation Handling

The system handles all four possible card orientations:

| Orientation             | Handled by                    | Mechanism                   |
| ----------------------- | ----------------------------- | --------------------------- |
| Landscape (0°)          | `detect_card()`               | Direct detection            |
| Portrait (90°)          | `detect_card_with_rotation()` | Tries rotated image         |
| Upside-down (180°)      | `assign_patch_labels()`       | Brightness-based relabeling |
| Portrait flipped (270°) | Both                          | 90° rotation + brightness   |

### Portrait Detection: `detect_card_with_rotation()`

**Problem**: Card photographed in portrait orientation fails landscape detection

**Solution**: Try detection on 90° rotated image if landscape fails

**Signature**:

```python
def detect_card_with_rotation(
    image: NDArray[np.uint8],
    debug: bool = False,
) -> tuple[DetectionResult, NDArray[np.uint8]]:
    """Detect card, trying portrait orientation if landscape fails.

    Returns:
        (DetectionResult, image_for_extraction)
        - corners are in the returned image's coordinate space
        - use image_for_extraction for extract_card()
    """
```

**Flow**:

```
detect_card(original) → success? → return (detection, original)
        ↓ fail
detect_card(rotated_90°) → success? → return (detection, rotated)
        ↓ fail
return (failure, original)
```

**Critical**: Returns the image used for detection so `extract_card()` uses matching coordinates.

### 180° Handling: `assign_patch_labels()`

**Problem**: Rectangle corners cannot distinguish 180° rotation geometrically

**Solution**: Use patch brightness as ground truth for semantic orientation

**Flow**:

```
detect_card_with_rotation() → (detection, image_for_extraction)
    ↓
extract_card(image_for_extraction, corners) → card_image (800×566)
    ↓
sample_card() → (CardSamples, debug_image)  # Position-indexed with gradient
    ↓
detect_orientation() → OrientationResult  # Darkest = Platinum
    ↓
build_correction_input() → CorrectionInput  # Mapped + normalized
```

**Removed functions**:

- ❌ `validate_patch_order()` - merged into `detect_orientation()`
- ❌ `flip_corners_180()` - not needed, we relabel instead of re-extract

---

## Gradient Compensation

### Overview

Uneven lighting across the card (e.g., left side darker) can corrupt brightness measurements. The system estimates and optionally compensates for horizontal gradients.

### Gradient Estimation

`sample_patches_extended()` samples left/center/right strips from each patch region. `estimate_illumination_gradient()` fits a linear model to brightness vs. x-position.

**Output**: `GradientInfo` with:

- `slope`: brightness change per pixel (positive = right brighter)
- `confidence`: R² of linear fit (0-1)

### Gradient Application Rules

In `build_correction_input()`:

| Condition                   | Action                       |
| --------------------------- | ---------------------------- |
| `gradient.confidence ≥ 0.3` | Apply gradient normalization |
| `gradient.confidence < 0.3` | Skip, use raw measurements   |

**Rationale**: Low-confidence gradients (e.g., non-linear lighting, noise) can invert brightness relationships when applied. Skipping prevents making things worse.

### Constants

| Constant                  | Value | Purpose                        |
| ------------------------- | ----- | ------------------------------ |
| `GRADIENT_STRIP_WIDTH`    | 0.20  | Sample 20% width strips        |
| `GRADIENT_MIN_CONFIDENCE` | 0.30  | Below this, skip normalization |

---

## Edge Cases

### Ambiguous Brightness

**Condition**: Non-monotonic order or patches too similar
**Example**: Pt=219, OW=220, W=200 (not ascending or descending)
**Cause**: Severe overexposure, underexposure, or poor lighting
**Action**: Raise `CalibrationError` with brightness diagnostics

### White Darker Than Off-White

**Condition**: `white_brightness ≤ off_white_brightness`
**Cause**: Uneven lighting, off-white near light source
**Action**: Use 2-point tone curve (Pt + W only), set `ambiguous_brightness=True`

### Off-White Darker Than Platinum

**Condition**: `off_white_brightness ≤ platinum_brightness`
**Cause**: Extreme lighting, misdetection
**Action**: Raise `CalibrationError` (invalid state)

### Detection Failure

**Condition**: No rectangle matching criteria
**Cause**: Card not visible, poor contrast, occlusion
**Action**: Return `DetectionResult(success=False)`

---

## Testing Requirements

### Unit Tests

- `sample_patches()` returns correct number of measurements
- `sample_patches()` converts BGR→RGB correctly
- `detect_orientation()` handles ascending brightness (correct orientation)
- `detect_orientation()` handles descending brightness (flipped orientation)
- `detect_orientation()` raises error on ambiguous brightness
- `build_correction_input()` uses 3-point curve when brightness order correct
- `build_correction_input()` uses 2-point curve when W ≤ OW
- `build_correction_input()` raises error when OW ≤ Pt

### Integration Tests

- Full pipeline with correctly oriented card
- Full pipeline with upside-down card
- Full pipeline with ambiguous lighting (error expected)

---

## Diagnostic Script

**Location**: `scripts/diagnose_detection.py`

**Purpose**: Generate stable, file-based diagnostic output for analyzing detection failures across all sample images.

**Usage**:
```bash
uv run python scripts/diagnose_detection.py
```

**Output** (`output/debug/`):
- `summary.md` — Markdown report with inline thumbnails
- `results.csv` — Sortable/filterable data (one row per image)
- `{image_stem}/` — Per-image folder with:
  - `00_original.jpg` — Resized thumbnail (1200px max)
  - `01_gray.jpg` — Grayscale conversion
  - `02_edges.jpg` — Edge detection output
  - `03_candidates.jpg` — All candidates found
  - `04_result.jpg` — Final detection (green box or red X)
  - `metadata.json` — Structured diagnostic data
  - `portrait/` — Portrait attempt debug images (if tried)

**Failure categories**:
- `no_candidates` — Contours found but all filtered out
- `low_score` — Candidates found but none scored high enough
- `processing_error` — Exception during processing
