# Project Plan: Image Calibrator

## Overview

Build a tool that normalizes images using a reference color card to reduce uncertainty for LLM-based clothing color evaluation.

**Target Use Case:** Preprocessing step for a 12-season style recommender where an LLM evaluates clothing color temperature, lightness, chroma, patterns, and texture.

---

## Phases

### Phase 1: Validation (Current)

Validate detection approach on existing 50-image dataset before committing to implementation or card redesign.

#### Tasks

- [x] **1.1** Set up Python environment with OpenCV, NumPy, Pillow
- [x] **1.2** Create project scaffolding
  - `pyproject.toml` with dependencies
  - `src/image_calibrator/` package structure
  - `src/image_calibrator/models.py` — data classes
  - `src/image_calibrator/errors.py` — exception classes
- [x] **1.3** Implement detection prototype
  - `src/image_calibrator/detection.py`
  - Contour detection with loose aspect ratio filtering (1.2–1.8)
  - Candidate scoring (prefer ~1.414 aspect ratio)
  - Perspective transform to canonical 800×566
  - Patch sampling at known positions
- [x] **1.4** Create validation notebook
  - `notebooks/exploration.ipynb`
  - Load sample images from `samples/`
  - Visualize detection steps (edges, contours, candidates)
  - Show detected corners overlaid on original
  - Batch run on all samples
- [x] **1.5** Run validation and categorize results
  - ✅ Detected correctly (corners accurate, patches sampled)
  - ⚠️ Detected but noisy (corners off, color values suspicious)
  - ❌ Failed to detect (no candidate found)
- [x] **1.6** Analyze failure cases in notebook
- [x] **1.7** Implement orientation correction
  - Brightness-based orientation detection (`detect_orientation()`)
  - Position-to-identity mapping in `build_correction_input()`
  - 2-point fallback when brightness order ambiguous
  - Gradient compensation with confidence gating
  - Per-channel LUT correction
- [x] **1.8** Decision: proceed with current card or redesign
  - Decision: **Redesign with ArUco markers** (see below)

#### Validation Results (52 images)

- **14 images**: Successfully calibrated with monotonic per-channel curves
- **37 images**: Card not detected (detection failure, not correction issue)
- **1 image**: CalibrationError (extreme lighting)

Detection success rate: ~27%. Most failures are detection-related (card not found), not orientation or correction issues.

#### Diagnostic Analysis (2026-02-01)

Ran `scripts/diagnose_detection.py` on all 52 samples:

| Failure Reason | Count |
| -------------- | ----- |
| no_candidates  | 34    |
| low_score      | 3     |

**Finding**: 34/37 failures are `no_candidates`—contours are found (100-300+ per image) but all are filtered out before scoring. This suggests the filtering criteria (aspect ratio, area, brightness, convexity) are too strict or the card is not forming closed contours.

Diagnostic output in `output/debug/` includes per-image debug images and `summary.md` for visual analysis.

#### Phase 1.8 Decision: ArUco Marker Redesign (2026-02-01)

**Decision**: Abandon edge-based contour detection. Redesign card with ArUco fiducial markers.

**Rationale**:

1. Edge detection fundamentally fails on low-contrast scenarios (white card on white/light fabric)
2. 45° rotated cards filtered out by aspect ratio heuristics
3. No tuning of thresholds can fix the core problem: card edges don't form detectable contours when contrast is insufficient

**New Detection Approach**:

- 4× ArUco markers (4×4_50 dictionary, IDs 0–3) at card corners
- `cv2.aruco.detectMarkers()` for robust, rotation-invariant detection
- Marker corners define card quad; perspective transform as before
- Patch positions calculated relative to marker positions

**New Card Design** (`card/`):

| Element         | Specification                                                                                             |
| --------------- | --------------------------------------------------------------------------------------------------------- |
| Card size       | A4 (210×297mm)                                                                                            |
| Markers         | 4× ArUco 4×4_50, 50mm each, corners                                                                       |
| Neutral patches | 5× 28mm: Black(30,30,30), DkGray(90,90,90), MidGray(128,128,128), LtGray(192,192,192), White(255,255,255) |
| Color patches   | 4× 40mm: Warm(230,150,80), Cool(80,180,200), Tan(200,175,145), Slate(140,155,175)                         |

**Artifacts Created**:

- `card/aruco_0.png` through `card/aruco_3.png` — ArUco marker images
- `card/calibration_card.html` — Printable A4 template

**Patch Value Notes**:

- Gray values are sRGB reference (reliable with inkjet)
- Color values are nominal sRGB (approximate until measured with colorimeter)
- For calibration, grays alone are sufficient for white balance + tone correction
- Colors provide relative hue references for downstream use

**Next Steps**:

1. Print card, test ArUco detection at 1–2m distance
2. Implement ArUco-based detection module
3. Update `detection.py` to use marker-based quad extraction
4. Update `correction.py` to sample patches from marker-relative positions

#### Success Criteria

- ≥90% detection success → proceed to Phase 2
- <90% detection success → analyze failures, potentially redesign card
- Orientation validation works on detected images (no ambiguous cases)

#### Blockers

- Need sample images copied to `samples/` folder

#### Deliverables

- Working detection module with orientation correction
- Validation notebook with results
- Detection diagnostic script (`scripts/diagnose_detection.py`)
- Orientation correction design document
- Go/no-go decision on card design

#### Phase 1 Findings

**Orientation Ambiguity**: Rectangular cards have 180° rotational symmetry. Corner detection cannot distinguish upright from upside-down orientation.

**Solution**: Use brightness-based patch identification. The darkest patch is always Platinum (~179). Detect orientation from which position (left/right) contains the darkest sample. No corner flipping needed—relabel patches instead.

**Lighting Gradient Issues**: Uneven lighting across the card can corrupt brightness measurements. When left side is lit differently than right side, raw samples may show inverted relationships.

**Solution**: Estimate horizontal illumination gradient via linear regression on sample strips. Apply correction only when confidence ≥ 0.3. Skip gradient normalization when confidence is low to avoid making things worse.

**Tone Curve Non-Monotonicity**: Separate white balance + luminance tone curve caused issues. WB could boost Platinum to near-white values before tone curve application, causing overexposure.

**Solution**: Per-channel LUT correction. Three independent R/G/B curves map measured→target directly, absorbing both WB and luminance correction. Monotonicity enforced per channel.

**2-Point Fallback**: When white measures darker than off-white (uneven lighting), use only Platinum + White for tone curve. Guarantees monotonicity.

See [`docs/orientation-correction.md`](orientation-correction.md) for orientation design.

---

### Phase 2: Core Library

Build the calibration library with detection and color correction.

#### Tasks

- [ ] **2.1** Define library API (functions, input/output types)
- [ ] **2.2** Implement card detection module
  - Contour detection
  - Aspect ratio filtering
  - Rectangle candidate scoring
  - Perspective transformation
- [ ] **2.3** Implement color correction module
  - Patch sampling (center of each third)
  - White balance calculation (per-channel scaling)
  - Grey neutralization
  - Tone curve fitting and application
- [ ] **2.4** Implement error handling
  - Card not found
  - Ambiguous detection (multiple candidates)
  - Lighting anomaly (clipped values)
- [ ] **2.5** Unit tests for detection and correction
- [ ] **2.6** Integration test on sample images

#### Dependencies

- Phase 1 complete (detection approach validated)
- Card design finalized (if redesign needed)

---

### Phase 3: CLI Interface

Wrap library in command-line interface for local testing and batch processing.

#### Tasks

- [ ] **3.1** Design CLI arguments and options
- [ ] **3.2** Implement single-image processing
- [ ] **3.3** Implement output options (file, stdout)
- [ ] **3.4** Add debug/visualization mode
- [ ] **3.5** Add JSON output for metadata

---

### Phase 4: MCP Server

Expose calibration as an MCP tool for agent/LLM invocation.

#### Tasks

- [ ] **4.1** Design MCP tool schema (input/output)
- [ ] **4.2** Implement MCP server wrapper
- [ ] **4.3** Handle image input (base64, file path, URL)
- [ ] **4.4** Structured error responses
- [ ] **4.5** Local testing with MCP client

---

### Phase 5: Deployment (Future)

Deploy as Azure Function or containerized service.

#### Tasks

- [ ] **5.1** Containerize MCP server
- [ ] **5.2** Azure Function configuration
- [ ] **5.3** CI/CD pipeline
- [ ] **5.4** Monitoring and logging

---

## Architecture

### Directory Layout

```
image_calibrator/
├── pyproject.toml
├── README.md
│
├── src/
│   └── image_calibrator/
│       ├── __init__.py         # Public API: calibrate, CalibrationResult
│       ├── models.py           # Data classes
│       ├── errors.py           # Exception classes
│       ├── detection.py        # Card detection
│       ├── correction.py       # Color correction
│       ├── calibrate.py        # Pipeline orchestration
│       │
│       ├── cli/
│       │   ├── __init__.py
│       │   └── main.py         # CLI entry point
│       │
│       └── __main__.py         # python -m image_calibrator
│
├── notebooks/
│   └── exploration.ipynb       # Validation and experimentation
│
├── samples/                    # Test images (gitignored)
│
├── tests/
│   ├── test_detection.py
│   ├── test_correction.py
│   └── test_calibrate.py
│
└── docs/
    └── project-plan.md
```

### Data Shapes

```python
@dataclass
class PatchMeasurement:
    name: str                              # "platinum", "off_white", "white"
    expected_rgb: tuple[int, int, int]
    measured_rgb: tuple[int, int, int]
    position: tuple[int, int, int, int]    # x, y, width, height

@dataclass
class DetectionResult:
    success: bool
    card_corners: list[tuple[int, int]] | None
    confidence: float
    error: str | None

@dataclass
class CorrectionParams:
    white_balance_factors: tuple[float, float, float]  # R, G, B
    tone_curve: list[tuple[int, int]]
    color_cast: str | None                 # "warm", "cool", None
    warnings: list[str]

@dataclass
class CalibrationResult:
    success: bool
    normalized_image: np.ndarray | None    # sRGB uint8
    detection: DetectionResult
    patches: list[PatchMeasurement]
    correction: CorrectionParams | None
    error: str | None
    details: str | None
```

### Module Responsibilities

| Module          | Responsibility                                                    | Dependencies          |
| --------------- | ----------------------------------------------------------------- | --------------------- |
| `models.py`     | Data classes only                                                 | None                  |
| `errors.py`     | Exception hierarchy                                               | None                  |
| `detection.py`  | Find card, extract corners, perspective transform, sample patches | OpenCV                |
| `correction.py` | Compute and apply color correction                                | NumPy                 |
| `calibrate.py`  | Orchestrate detection → correction pipeline                       | detection, correction |
| `cli/main.py`   | Command-line interface                                            | calibrate             |

### Interface Signatures

```python
# detection.py
def detect_card(image: np.ndarray) -> DetectionResult
def extract_card(image: np.ndarray, corners: list) -> np.ndarray
def sample_patches(card_image: np.ndarray) -> list[PatchMeasurement]

# correction.py
def compute_correction(patches: list[PatchMeasurement]) -> CorrectionParams
def apply_correction(image: np.ndarray, params: CorrectionParams) -> np.ndarray

# calibrate.py
def calibrate(image: np.ndarray) -> CalibrationResult
def calibrate_file(path: Path) -> CalibrationResult
```

### Error Hierarchy

```python
class CalibrationError(Exception): ...
class CardNotFoundError(CalibrationError): ...
class AmbiguousDetectionError(CalibrationError): ...
class LightingAnomalyError(CalibrationError): ...
```

---

## Uncertainties

| Uncertainty                              | Impact                    | Mitigation                                       |
| ---------------------------------------- | ------------------------- | ------------------------------------------------ |
| Detection reliability on existing card   | May require card redesign | Phase 1 validation before implementation         |
| Background contrast varies across images | Detection failures        | Analyze failures, consider adaptive thresholding |
| White card on light backgrounds          | Ambiguous detection       | Add black border if needed                       |
| LLM perception improvement               | Whole premise             | Test before/after with LLM evaluation            |
| Optimal tone curve fitting               | Correction quality        | Test linear vs polynomial on real images         |

---

## Decisions Made

| Decision                 | Rationale                                         |
| ------------------------ | ------------------------------------------------- |
| Classical CV over ML     | Controlled conditions don't require ML complexity |
| Three-point grey ramp    | Sufficient for brightness + cast correction       |
| sRGB output              | LLM vision models see sRGB                        |
| Python library first     | Reusable core, interface layers on top            |
| Test existing card first | Avoid premature card redesign                     |

---

## Decisions Deferred

| Decision                        | Defer Until                              |
| ------------------------------- | ---------------------------------------- |
| Card redesign (border, anchors) | After Phase 1 validation                 |
| Hue reference patch             | If LLM misreads hues after normalization |
| Azure vs local deployment       | After core functionality works           |
| Batch processing                | After single-image works                 |

---

## Reference Card Design (If Redesign Needed)

```
┌─────────────────────────────────────────────────────────┐
│ ■                                                       │  ← Black border
│   ┌───────────┬───────────┬───────────┐                 │
│   │           │           │           │                 │
│   │  Platinum │ Off-White │   White   │                 │
│   │  #B3B3B3  │  #F2F2F2  │  #FFFFFF  │                 │
│   │           │           │           │                 │
│   └───────────┴───────────┴───────────┘                 │
│                                                       ■ │  ← Corner anchors
└─────────────────────────────────────────────────────────┘
```

---

## CLI Design (Phase 3)

```
image-calibrator <image_path> [options]

Arguments:
  image_path          Path to image file

Options:
  -o, --output PATH   Save normalized image to PATH
  --json              Output result as JSON (to stdout)
  --debug             Save debug visualization alongside output
  --quiet             Suppress progress output

Examples:
  image-calibrator photo.jpg -o normalized.jpg
  image-calibrator photo.jpg --json > result.json
  image-calibrator photo.jpg -o out.jpg --debug
```

### JSON Output Format

```json
{
  "success": true,
  "input_path": "photo.jpg",
  "detection": {
    "success": true,
    "confidence": 0.92,
    "card_corners": [
      [100, 50],
      [500, 55],
      [495, 350],
      [98, 345]
    ]
  },
  "patches": {
    "platinum": { "expected": [179, 179, 179], "measured": [165, 170, 175] },
    "off_white": { "expected": [242, 242, 242], "measured": [230, 235, 240] },
    "white": { "expected": [255, 255, 255], "measured": [240, 245, 250] }
  },
  "correction": {
    "white_balance": [1.06, 1.04, 1.02],
    "color_cast": "cool",
    "warnings": []
  }
}
```

### Error Response Format

```json
{
  "success": false,
  "error": "card_not_found",
  "details": "No rectangle matching expected aspect ratio detected",
  "suggestions": [
    "Ensure card is fully visible in frame",
    "Check for occlusion or glare",
    "Ensure sufficient contrast with background"
  ]
}
```

---

## Next Steps

1. Copy sample images to `samples/` folder
2. Create project scaffolding (pyproject.toml, package structure)
3. Implement detection module
4. Create validation notebook
5. Run validation and analyze results
