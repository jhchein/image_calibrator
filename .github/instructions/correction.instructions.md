````instructions
---
applyTo: ["src/image_calibrator/correction.py", "tests/test_correction.py"]
---

# Correction Module Instructions

## Purpose

Apply color correction to normalize an image based on measured reference patch values.

## History

- **v1.0**: 3-patch correction (Platinum, Off-White, White) with orientation detection
- **v2.0** (2026-02-01): 5-point neutral correction with ArUco card (no orientation detection needed)

---

## Reference Values (Target)

### Neutral Patches (used for correction)

| Patch      | sRGB            | Relative Luminance |
| ---------- | --------------- | ------------------ |
| Black      | (30, 30, 30)    | 0.01               |
| Dark Gray  | (90, 90, 90)    | 0.10               |
| Mid Gray   | (128, 128, 128) | 0.21               |
| Light Gray | (192, 192, 192) | 0.52               |
| White      | (255, 255, 255) | 1.00               |

### Color Patches (future use, approximate)

| Patch | sRGB            | Notes                    |
| ----- | --------------- | ------------------------ |
| Warm  | (230, 150, 80)  | Approximate until measured |
| Cool  | (80, 180, 200)  | Approximate until measured |
| Tan   | (200, 175, 145) | Approximate until measured |
| Slate | (140, 155, 175) | Approximate until measured |

**Note**: Color patch values are nominal sRGB. Actual printed values will vary by printer. For precise color correction, measure printed patches with a colorimeter.

---

## Correction Architecture

### Per-Channel LUT Correction

The correction uses **three independent tone curves** (R, G, B), each mapping measured values directly to target values. This approach absorbs both white balance and luminance correction into a single step per channel.

**Why per-channel?**
- Handles color cast naturally: if B channel is low, B-curve boosts more aggressively
- Single LUT application per channel is efficient
- No separate WB step that could cause clipping

### Data Flow

```
list[PatchMeasurement] (from detection)
    ├── black, dark_gray, mid_gray, light_gray, white
    └── (optionally) warm, cool, tan, slate

          ↓ compute_correction()

CorrectionParams
    ├── channel_curves: {R: ChannelCurve, G: ChannelCurve, B: ChannelCurve}
    ├── white_balance_factors: tuple (informational only)
    ├── color_cast: "warm" | "cool" | None
    └── warnings: list[str]

          ↓ apply_correction()

Corrected image (uint8, BGR)
```

### Building Per-Channel Curves

For each channel (R, G, B):

1. Start with black anchor from measured black patch
2. Add points from all 5 neutral patches: `(measured_rgb[channel], target_rgb[channel])`
3. Sort by measured value
4. Enforce monotonicity: each target ≥ previous target
5. Interpolate using piecewise linear or monotonic spline

**Example** (warm lighting with low blue):
```
R: [(25, 30), (95, 90), (135, 128), (200, 192), (240, 255)]
G: [(28, 30), (88, 90), (125, 128), (188, 192), (230, 255)]
B: [(20, 30), (75, 90), (110, 128), (170, 192), (205, 255)]  # B lower → larger boost
```

### 5-Point vs Fewer Points

| Condition                     | Curve Type | Points Used                |
| ----------------------------- | ---------- | -------------------------- |
| All 5 patches valid           | 5-point    | Black → White              |
| Some patches invalid/clipped  | N-point    | Valid patches only         |
| Fewer than 2 valid            | Error      | CalibrationError           |

**Monotonicity enforcement**: If measured values are out of order (e.g., dark_gray darker than black due to noise), enforce monotonicity by adjusting target values.

---

## Anomaly Detection

| Condition            | Threshold            | Warning                | Impact                     |
| -------------------- | -------------------- | ---------------------- | -------------------------- |
| White clipped        | measured_white > 250 | `"overexposed"`        | Highlights may be lost     |
| White too dark       | measured_white < 200 | `"underexposed"`       | Noise amplification risk   |
| Black too bright     | measured_black > 60  | `"low_shadow_contrast"`| Shadow detail may be lost  |
| Strong color cast    | \|R-B\| > 30 on gray | `"strong_color_cast"`  | Correction may be aggressive |
| Non-monotonic grays  | (detected)           | `"non_monotonic"`      | Unusual lighting           |

---

## Output

- Corrected image in sRGB (uint8, 0-255, BGR format for OpenCV)
- `CorrectionParams` with:
  - `channel_curves`: dict of `ChannelCurve` objects (primary correction)
  - `white_balance_factors`: (R, G, B) multipliers (informational only)
  - `color_cast`: "warm", "cool", or None
  - `warnings`: list of anomaly warnings

---

## Key Data Structures

### ChannelCurve

```python
@dataclass
class ChannelCurve:
    channel: Literal["R", "G", "B"]
    points: list[tuple[int, int]]  # (measured, target), sorted by measured
```

### PatchMeasurement

```python
@dataclass
class PatchMeasurement:
    name: str                       # "black", "dark_gray", etc.
    expected_rgb: tuple[int, int, int]
    measured_rgb: tuple[int, int, int]
    bbox: tuple[int, int, int, int]  # sampling region
```

---

## Interface

### `compute_correction()`

```python
def compute_correction(patches: list[PatchMeasurement]) -> CorrectionParams:
    """Compute per-channel correction from neutral patches.

    Args:
        patches: List of PatchMeasurement (at least black and white required)

    Returns:
        CorrectionParams with channel curves and diagnostics

    Raises:
        CalibrationError: If fewer than 2 valid neutral patches
    """
```

### `apply_correction()`

```python
def apply_correction(
    image: NDArray[np.uint8],
    params: CorrectionParams,
) -> NDArray[np.uint8]:
    """Apply LUT correction to image.

    Args:
        image: Input image (BGR, uint8)
        params: Correction parameters with channel curves

    Returns:
        Corrected image (BGR, uint8)
    """
```

**Implementation**:

```python
# Build LUTs for each channel
luts = {}
for channel in ["R", "G", "B"]:
    curve = params.channel_curves[channel]
    lut = build_lut_from_points(curve.points)  # 256-entry lookup table
    luts[channel] = lut

# Apply LUTs (image is BGR)
result = image.copy()
result[:, :, 2] = luts["R"][image[:, :, 2]]  # R channel
result[:, :, 1] = luts["G"][image[:, :, 1]]  # G channel
result[:, :, 0] = luts["B"][image[:, :, 0]]  # B channel
```

---

## Implementation Notes

- All intermediate operations in floating point
- Convert to uint8 only at final output
- Preserve original image; return new array
- Use `np.interp` for piecewise linear interpolation
- Log measured values at DEBUG level

---

## Testing Requirements

### Unit Tests

- `compute_correction()` builds valid curves from 5 patches
- `compute_correction()` handles missing patches gracefully
- `compute_correction()` detects anomalies (overexposure, color cast)
- `apply_correction()` maps measured → target correctly
- LUT interpolation is monotonic

### Integration Tests

- Full correction on sample images with known lighting
- Verify corrected neutral patches are within tolerance of targets

```

```
````
