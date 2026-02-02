---
applyTo: ["src/image_calibrator/detection.py", "tests/test_detection.py"]
---

# Detection Module Instructions

## Purpose

Detect the ArUco-marked calibration card in an image and extract RGB measurements from patch positions.

## History

- **v1.0**: Edge-based contour detection with 3-patch card (failed 73% of images)
- **v2.0** (2026-02-01): ArUco marker detection with 9-patch card

---

## Configuration Constants

| Constant              | Value                                                                  | Rationale                                |
| --------------------- | ---------------------------------------------------------------------- | ---------------------------------------- |
| `ARUCO_DICT`          | `cv2.aruco.DICT_4X4_50`                                                | Small markers, sufficient for 4 IDs      |
| `MARKER_IDS`          | `{0: "top-left", 1: "top-right", 2: "bottom-left", 3: "bottom-right"}` | Corner mapping                           |
| `CANONICAL_WIDTH`     | 800                                                                    | Output width after perspective transform |
| `CANONICAL_HEIGHT`    | 1131                                                                   | A4 aspect ratio (800 × √2)               |
| `PATCH_SAMPLE_MARGIN` | 0.15                                                                   | Sample center 70% of each patch          |
| `MIN_MARKERS`         | 3                                                                      | Minimum for 3-marker fallback            |

---

## Detection Pipeline

1. Load image (BGR, uint8)
2. Detect ArUco markers with `cv2.aruco.ArucoDetector`
3. Match detected marker IDs to expected positions (0-3)
4. If 4 markers: use outer corners directly
5. If 3 markers: infer 4th corner (parallelogram assumption)
6. If <3 markers: detection fails
7. Build card quadrilateral from marker outer corners
8. Perspective transform to canonical 800×1131
9. Sample patches at fixed positions

---

## Card Layout

### Physical Card (A4: 210mm × 297mm)

```
┌─────────────────────────────────────┐
│  [ID 0]                    [ID 1]  │  ← 50mm markers
│   50mm                      50mm   │
│                                     │
│        ┌───┬───┬───┬───┬───┐       │
│        │Blk│DkG│Mid│LtG│Wht│       │  ← Neutral patches (28mm)
│        │   │   │   │   │   │       │
│        └───┴───┴───┴───┴───┘       │
│                                     │
│        ┌────┬────┬────┬────┐       │
│        │Warm│Cool│Tan │Slat│       │  ← Color patches (40mm)
│        │    │    │    │    │       │
│        └────┴────┴────┴────┘       │
│                                     │
│  [ID 2]                    [ID 3]  │  ← 50mm markers
│   50mm                      50mm   │
└─────────────────────────────────────┘
```

### Canonical Space (800 × 1131 pixels)

Marker outer corners map to:

- ID 0 (top-left): (0, 0)
- ID 1 (top-right): (800, 0)
- ID 2 (bottom-left): (0, 1131)
- ID 3 (bottom-right): (800, 1131)

---

## Marker Detection

### `detect_card()` - Find ArUco Markers

**Signature**:

```python
def detect_card(image: NDArray[np.uint8]) -> CardDetection:
    """Detect ArUco markers and compute card quadrilateral.

    Returns:
        CardDetection with:
        - success: True if ≥3 markers found
        - markers: list of MarkerDetection
        - card_quad: 4×2 array of outer card corners (or None)
        - confidence: markers_found / 4
        - error: error message if failed
    """
```

### Marker Corner Extraction

Each ArUco marker returns 4 corners (clockwise from top-left of marker):

```
marker.corners[0] = top-left
marker.corners[1] = top-right
marker.corners[2] = bottom-right
marker.corners[3] = bottom-left
```

For the card quad, use the **outer corner** of each marker:

- ID 0 (top-left marker): use `corners[0]` (top-left of marker)
- ID 1 (top-right marker): use `corners[1]` (top-right of marker)
- ID 2 (bottom-left marker): use `corners[3]` (bottom-left of marker)
- ID 3 (bottom-right marker): use `corners[2]` (bottom-right of marker)

### 3-Marker Fallback

When only 3 markers detected, infer the 4th using parallelogram geometry:

```python
# If marker N is missing, compute from other 3:
# opposite_corner = adjacent_1 + adjacent_2 - diagonal
if missing == 0:
    corner_0 = corner_1 + corner_2 - corner_3
elif missing == 1:
    corner_1 = corner_0 + corner_3 - corner_2
elif missing == 2:
    corner_2 = corner_0 + corner_3 - corner_1
elif missing == 3:
    corner_3 = corner_1 + corner_2 - corner_0
```

Set `confidence = 0.75` when using fallback.

---

## Perspective Transform

### `extract_card()` - Transform to Canonical Space

**Signature**:

```python
def extract_card(
    image: NDArray[np.uint8],
    card_quad: NDArray[np.float32],
) -> NDArray[np.uint8]:
    """Perspective-transform card region to canonical 800×1131.

    Args:
        image: Source image (BGR, uint8)
        card_quad: 4×2 array of card corners in image space
                   Order: [top-left, top-right, bottom-left, bottom-right]

    Returns:
        Transformed card image (800×1131, BGR, uint8)
    """
```

**Implementation**:

```python
dst_points = np.array([
    [0, 0],
    [CANONICAL_WIDTH, 0],
    [0, CANONICAL_HEIGHT],
    [CANONICAL_WIDTH, CANONICAL_HEIGHT],
], dtype=np.float32)

matrix = cv2.getPerspectiveTransform(card_quad, dst_points)
card_image = cv2.warpPerspective(image, matrix, (CANONICAL_WIDTH, CANONICAL_HEIGHT))
```

---

## Patch Sampling

### Patch Reference Values

**Neutral patches** (used for correction):

| Name       | sRGB            | Purpose          |
| ---------- | --------------- | ---------------- |
| black      | (30, 30, 30)    | Shadow anchor    |
| dark_gray  | (90, 90, 90)    | Quarter tone     |
| mid_gray   | (128, 128, 128) | Middle gray      |
| light_gray | (192, 192, 192) | Three-quarter    |
| white      | (255, 255, 255) | Highlight anchor |

**Color patches** (future use, approximate values):

| Name  | sRGB            | Purpose           |
| ----- | --------------- | ----------------- |
| warm  | (230, 150, 80)  | Warm/orange ref   |
| cool  | (80, 180, 200)  | Cool/cyan ref     |
| tan   | (200, 175, 145) | Neutral-warm skin |
| slate | (140, 155, 175) | Neutral-cool ref  |

### Patch Positions

Positions in canonical space (800 × 1131 pixels), measured from actual printed card (2026-02-02):

```python
# Measured from extracted card image
# Neutral row: patch width ~115px, spacing ~135px, y ~429px
# Color row: patch width ~165px, spacing ~185px, y ~653px
PATCH_POSITIONS = {
    # Neutral row: first center at x=131.5px, spacing=135px, y=429px
    "black":      (0.164, 0.379),
    "dark_gray":  (0.333, 0.379),
    "mid_gray":   (0.502, 0.379),
    "light_gray": (0.671, 0.379),
    "white":      (0.839, 0.379),
    # Color row: first center at x=123px, spacing=185px, y=653px
    "warm":       (0.154, 0.577),
    "cool":       (0.385, 0.577),
    "tan":        (0.616, 0.577),
    "slate":      (0.847, 0.577),
}
```

**Patch sample size**: 40×40 pixels (20px radius from center).

### `sample_patches()` - Extract RGB Measurements

**Signature**:

```python
def sample_patches(card_image: NDArray[np.uint8]) -> list[PatchMeasurement]:
    """Sample all 9 patches from canonical card image.

    Args:
        card_image: Perspective-corrected card (800×1131, BGR)

    Returns:
        List of PatchMeasurement for each patch
    """
```

**Sampling logic**:

```python
for name, (x_frac, y_frac) in PATCH_POSITIONS.items():
    # Convert fraction to pixel coordinates
    cx = int(x_frac * CANONICAL_WIDTH)
    cy = int(y_frac * CANONICAL_HEIGHT)

    # Sample region with margin (center 70% of patch)
    half_size = int(PATCH_SIZE * 0.35)  # 35% radius = 70% diameter
    region = card_image[cy-half_size:cy+half_size, cx-half_size:cx+half_size]

    # Compute mean BGR, convert to RGB
    mean_bgr = region.mean(axis=(0, 1))
    measured_rgb = (int(mean_bgr[2]), int(mean_bgr[1]), int(mean_bgr[0]))

    patches.append(PatchMeasurement(
        name=name,
        expected_rgb=REFERENCE_PATCHES[name],
        measured_rgb=measured_rgb,
        ...
    ))
```

---

## Orientation Handling

**No orientation detection needed.**

ArUco markers provide absolute orientation via their IDs. ID 0 is always top-left, ID 1 is always top-right, etc. The card cannot be "upside-down" because the markers tell us which way is up.

---

## Data Structures

### MarkerDetection

```python
@dataclass
class MarkerDetection:
    """Single ArUco marker detection."""
    marker_id: int                    # 0-3
    corners: NDArray[np.float32]      # 4×2, clockwise from top-left
```

### CardDetection

```python
@dataclass
class CardDetection:
    """ArUco-based card detection result."""
    success: bool
    markers: list[MarkerDetection]    # Detected markers (0-4)
    card_quad: NDArray[np.float32] | None  # 4×2 outer card corners
    confidence: float                 # markers_found / 4
    error: str | None
```

---

## Error Handling

| Condition       | Action                                |
| --------------- | ------------------------------------- |
| 0-2 markers     | Return `CardDetection(success=False)` |
| 3 markers       | Use fallback, set confidence=0.75     |
| 4 markers       | Normal path, confidence=1.0           |
| Transform fails | Raise `CalibrationError`              |

---

## Testing Requirements

### Unit Tests

- `detect_card()` finds all 4 markers in test image
- `detect_card()` handles 3-marker fallback correctly
- `detect_card()` returns failure for <3 markers
- `extract_card()` produces correct dimensions (800×1131)
- `sample_patches()` returns 9 measurements
- `sample_patches()` converts BGR→RGB correctly

### Integration Tests

- Full detection pipeline on sample images
- Detection at various distances/angles
- Handling of partial occlusion (3 markers visible)

---

## Probe Script

**Location**: `scripts/probe_aruco.py`

**Purpose**: Validate ArUco detection before implementing the full module.

**Usage**:

```bash
uv run python scripts/probe_aruco.py samples/
```

**Output**: Detection results per image, annotated images in `output/probe/`

---

## Resolved Questions (2026-02-02)

1. **Patch positions**: Measured from actual extracted card image. See PATCH_POSITIONS above.
2. **Patch sample size**: Set to 40×40 pixels (PATCH_SAMPLE_SIZE = 40).
