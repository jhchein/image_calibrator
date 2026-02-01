````instructions
---
applyTo: ["src/image_calibrator/correction.py", "tests/test_correction.py"]
---

# Correction Module Instructions

## Purpose

Apply color correction to normalize an image based on measured reference patch values.

## Reference Values (Target)

| Patch     | sRGB Hex | RGB (0-255)       | Relative Luminance |
| --------- | -------- | ----------------- | ------------------ |
| Platinum  | #B3B3B3  | (179, 179, 179)   | 0.45               |
| Off-White | #F2F2F2  | (242, 242, 242)   | 0.90               |
| White     | #FFFFFF  | (255, 255, 255)   | 1.00               |

---

## Correction Architecture

### Per-Channel LUT Correction (Current Implementation)

The correction uses **three independent tone curves** (R, G, B), each mapping measured values directly to target values. This approach absorbs both white balance and luminance correction into a single step per channel.

**Why per-channel?**
- Separate WB + luminance tone curve caused issues when WB boosted values before the tone curve (e.g., Platinum at 180 → WB boosted to 238 → tone curve mapped to 255)
- Per-channel curves handle color cast naturally: if B channel is low, B-curve boosts more aggressively
- Single LUT application per channel is efficient

### Data Flow

```
CorrectionInput (from detection)
    ├── white_rgb: tuple[int, int, int]
    ├── tone_points: list[ToneCurvePoint]  # sorted by measured
    └── ambiguous_brightness: bool

          ↓ compute_correction_from_input()

CorrectionParams
    ├── channel_curves: {R: ChannelCurve, G: ChannelCurve, B: ChannelCurve}
    ├── white_balance_factors: tuple (informational only, not applied)
    ├── tone_curve: list[tuple] (DEPRECATED, kept for backward compat)
    ├── color_cast: "warm" | "cool" | None
    └── warnings: list[str]

          ↓ apply_correction()

Corrected image (uint8, BGR)
```

### Building Per-Channel Curves

For each channel (R, G, B):

1. Start with black anchor: `(0, 0)`
2. Add points from `tone_points`: `(measured_rgb[i], target_rgb[i])`
3. Sort by measured value
4. Enforce monotonicity: each target ≥ previous target

**Example** (warm lighting with low blue):
```
R: [(0, 0), (220, 179), (230, 255)]  # measured Pt=220, W=230
G: [(0, 0), (202, 179), (214, 255)]
B: [(0, 0), (180, 179), (192, 255)]  # B channel lower → larger boost
```

### 2-Point vs 3-Point Curves

| Condition                       | Curve Type | Points Used      |
| ------------------------------- | ---------- | ---------------- |
| W > OW > Pt (normal)            | 3-point    | Pt, OW, W        |
| W ≤ OW (uneven lighting)        | 2-point    | Pt, W only       |
| OW ≤ Pt                         | Error      | CalibrationError |

**Rationale**: When white measures darker than off-white (uneven lighting), including off-white creates non-monotonic curves. Using only Platinum and White guarantees monotonicity.

---

## Anomaly Detection

| Condition           | Threshold            | Warning              | Impact                        |
| ------------------- | -------------------- | -------------------- | ----------------------------- |
| White clipped       | measured_white > 250 | `"overexposed"`      | Highlights may be lost        |
| White too dark      | measured_white < 200 | `"underexposed"`     | Noise amplification risk      |
| Strong color cast   | \|R-B\| > 20         | `"strong_color_cast"`| Correction may be aggressive  |
| Platinum too bright | measured_pt > 200    | `"low_contrast"`     | Card may be overexposed       |
| Platinum too dark   | measured_pt < 150    | `"high_contrast"`    | Scene lighting uneven         |
| W ≤ OW brightness   | (detected)           | `"ambiguous_brightness"` | Using 2-point fallback    |

---

## Output

- Corrected image in sRGB (uint8, 0-255, BGR format)
- `CorrectionParams` with:
  - `channel_curves`: dict of `ChannelCurve` objects (primary correction)
  - `white_balance_factors`: (R, G, B) multipliers (informational only)
  - `tone_curve`: DEPRECATED list of (input, output) pairs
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

### ToneCurvePoint

```python
@dataclass
class ToneCurvePoint:
    measured: int           # luminance (for legacy tone_curve)
    target: int             # luminance
    measured_rgb: tuple     # full RGB (for per-channel)
    target_rgb: tuple       # full RGB
    source: str             # "platinum", "off_white", "white"
```

---

## Implementation Notes

- All intermediate operations in floating point
- Convert to uint8 only at final output
- Preserve original image; return new array
- Log measured values at DEBUG level
- Monotonicity is enforced in `_build_per_channel_curves()`

```

```
````
