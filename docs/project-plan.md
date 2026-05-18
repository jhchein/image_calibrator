# Project Plan: Image Calibrator

## Overview

Build a tool that normalizes images using a reference color card to reduce uncertainty for LLM-based clothing color evaluation.

**Target Use Case:** Preprocessing step for a 12-season style recommender where an LLM evaluates clothing color temperature, lightness, chroma, patterns, and texture.

---

## Phases

### Phase 1: Validation (Complete)

Validated detection approach. Edge-based detection failed; pivoted to ArUco markers.

#### Tasks

- [x] **1.1** Set up Python environment with OpenCV, NumPy, Pillow
- [x] **1.2** Create project scaffolding
  - `pyproject.toml` with dependencies
  - `src/image_calibrator/` package structure
  - `src/image_calibrator/models.py` — data classes
  - `src/image_calibrator/errors.py` — exception classes
- [x] **1.3** Implement detection prototype (edge-based)
  - ❌ Failed: 73% detection failure rate on 52 images
- [x] **1.4** Create validation notebook
- [x] **1.5** Run validation and categorize results
- [x] **1.6** Analyze failure cases
- [x] **1.7** Implement orientation correction (for edge-based detection)
  - ⚠️ Obsolete: ArUco markers provide orientation via IDs
- [x] **1.8** Decision: proceed with current card or redesign
  - Decision: **Redesign with ArUco markers**
- [x] **1.9** ArUco card design and validation
  - Created `card/calibration_card.html` — printable A4 template
  - Created `card/aruco_*.png` — ArUco marker images
  - Validated with `scripts/probe_aruco.py` — 6/6 usable images detected (100%)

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

_Note: These findings apply to the obsolete edge-based v1.0 card. The ArUco v2.0 card eliminates orientation ambiguity via marker IDs._

---

### Phase 2: Core Library (Complete)

Build the calibration library with ArUco-based detection and color correction.

#### Tasks

- [x] **2.1** Update `models.py` for ArUco architecture
  - Added `MarkerDetection`, `CardDetection` dataclasses
  - Updated `PatchMeasurement` for 9-patch card
  - Removed obsolete orientation/gradient types
- [x] **2.2** Implement ArUco detection module (`detection.py`)
  - `detect_card()` — find ArUco markers, compute card quad
  - `extract_card()` — perspective transform to 800×1131
  - `sample_patches()` — sample 9 patches at calibrated positions
  - 3-marker fallback (infer 4th corner via parallelogram geometry)
- [x] **2.3** Implement color correction module (`correction.py`)
  - `compute_correction()` — 5-point per-channel curves from neutral patches
  - `apply_correction()` — LUT-based image correction
- [x] **2.4** Implement pipeline orchestration (`calibrate.py`)
  - `calibrate()` — detect → sample → correct
  - `save_result()` — write corrected image to file
- [x] **2.5** Implement error handling
  - Card not found (<3 markers)
  - Patch anomaly detection (overexposed, underexposed, non-monotonic)
- [x] **2.6** Unit tests for detection and correction
  - 36 tests covering detection, correction, calibration
- [x] **2.7** Integration test on sample images
  - 6/6 sample images processed successfully

#### Patch Position Calibration (2026-02-02)

Patch positions measured from actual extracted card image:

| Row                 | First X | Spacing | Y     |
| ------------------- | ------- | ------- | ----- |
| Neutral (5 patches) | 0.164   | 0.169   | 0.379 |
| Color (4 patches)   | 0.154   | 0.231   | 0.577 |

Sample size: 40×40 pixels per patch.

#### Dependencies

- Phase 1 complete ✅
- ArUco card printed and validated ✅

---

### Phase 3: CLI Interface ✅

Wrap library in command-line interface for local testing and batch processing.

#### Tasks

- [x] **3.1** Design CLI arguments and options
- [x] **3.2** Implement single-image processing
- [x] **3.3** Implement output options (file, stdout)
- [x] **3.4** Add debug/visualization mode
- [x] **3.5** Add JSON output for metadata

#### Implementation Details

| Component     | File                | Description                                                |
| ------------- | ------------------- | ---------------------------------------------------------- |
| Entry point   | `cli/main.py`       | argparse-based CLI with --output, --json, --debug, --quiet |
| Debug overlay | `cli/debug.py`      | Draws markers, card quad, status on original image         |
| Tests         | `tests/test_cli.py` | 11 tests covering paths, exit codes, JSON output           |

#### Usage

```bash
# Basic
image-calibrator photo.jpg

# Custom output
image-calibrator photo.jpg -o corrected.jpg

# With debug overlay
image-calibrator photo.jpg --debug

# JSON metadata to stdout
image-calibrator photo.jpg --json
```

#### Exit Codes

| Code | Meaning                                   |
| ---- | ----------------------------------------- |
| 0    | Success                                   |
| 1    | Calibration failed (card not found, etc.) |
| 2    | Error (file not found, I/O error, etc.)   |

---

### Phase 3.5: Batch Processing ✅

Extend CLI to process directories of images.

#### Tasks

- [x] **3.5.1** Add `--output-dir` argument
- [x] **3.5.2** Implement `_is_skippable()` and `_discover_images()`
- [x] **3.5.3** Implement `_process_batch()` with summary
- [x] **3.5.4** Update `main()` to route file vs directory
- [x] **3.5.5** Add batch tests (19 new tests)

#### Design

**Input Detection**: `Path.is_dir()` distinguishes file vs directory mode.

**File Discovery**:

```python
IMAGE_EXTENSIONS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png"})
SKIP_SUFFIXES: tuple[str, ...] = ("_calibrated", "_debug")
```

**Skip Logic**: Files ending with `_calibrated` or `_debug` are excluded.

**CLI Changes**:

```
image-calibrator <path> [options]

Positional:
  path              Image file OR directory containing images

New Option:
  --output-dir DIR  Output directory for batch mode (default: same as input)

Constraint:
  --output (-o) errors when path is a directory
```

**Output Routing**:

| Input               | `--output-dir` | Output Location                |
| ------------------- | -------------- | ------------------------------ |
| `samples/photo.jpg` | (none)         | `samples/photo_calibrated.jpg` |
| `samples/photo.jpg` | `output/`      | `output/photo_calibrated.jpg`  |

**Summary Output** (to stderr):

```
Batch complete: 5 processed, 2 skipped, 1 failed
Failed:
  samples/dark.jpg: card_not_found
```

**Exit Codes** (batch mode):

| Code | Meaning                                           |
| ---- | ------------------------------------------------- |
| 0    | All images processed successfully                 |
| 1    | Some images failed calibration (partial success)  |
| 2    | Fatal error (bad args, directory not found, etc.) |

#### Trade-offs

| Decision                       | Rationale                             |
| ------------------------------ | ------------------------------------- |
| No `--dry-run`                 | Low value, adds complexity            |
| No recursion                   | Flat directories are typical use case |
| No parallelism                 | Simplicity; I/O bound anyway          |
| `--output` errors on directory | Prevents ambiguity                    |
| Summary to stderr              | stdout reserved for JSON              |

#### Dependencies

- Phase 3 complete ✅

---

### Phase 4: MCP Server (Complete)

Expose calibration as an MCP tool for agent/LLM invocation.

#### Architecture Decision

Use the **self-hosted MCP SDK** approach (not Azure Functions MCP extension) for portability:

- Same code runs locally (stdio) and in Azure (streamable-http)
- No vendor lock-in
- Uses official `mcp` Python SDK

#### Transport Strategy

| Mode           | Transport                   | Use Case                           |
| -------------- | --------------------------- | ---------------------------------- |
| Local (stdio)  | stdio                       | CLI tools, VS Code, GitHub Copilot |
| Azure Function | streamable-http (stateless) | Cloud deployment, API access       |

#### Tasks

- [x] **4.1** Add `mcp[cli]` to optional dependencies
- [x] **4.2** Implement `mcp_server.py` with `calibrate_image` tool
- [x] **4.3** Handle base64 input/output with cv2
- [x] **4.4** Add `--http` flag for transport selection
- [x] **4.5** Add entry point `image-calibrator-mcp`
- [x] **4.6** Test locally with MCP Inspector
- [x] **4.7** Add Azure Functions scaffolding (host.json, azure_functions/)

#### Tool Schema

```json
{
  "name": "calibrate_image",
  "description": "Normalize an image using a reference color card",
  "inputSchema": {
    "type": "object",
    "properties": {
      "image_base64": {
        "type": "string",
        "description": "Base64-encoded image data (JPEG or PNG)"
      },
      "image_path": {
        "type": "string",
        "description": "Absolute path to image file (local mode only)"
      },
      "save_debug": {
        "type": "boolean",
        "default": false,
        "description": "Include debug visualization in response"
      }
    }
  }
}
```

**Input priority**: `image_base64` > `image_path` (first present wins)

**URL support**: Deferred to Phase 4.x (would add `httpx` dependency)

#### Output Schema

```json
{
  "success": true,
  "calibrated_image_base64": "...",
  "debug_image_base64": "...",
  "detection": { "confidence": 1.0, "markers": [...] },
  "patches": { "black": {...}, ... },
  "correction": { "white_balance": [...], "warnings": [...] },
  "error": null,
  "details": null
}
```

#### Image Size Limits

| Size    | Behavior                         |
| ------- | -------------------------------- |
| ≤ 5 MB  | Process normally                 |
| 5-10 MB | Warn in response, process anyway |
| > 10 MB | Reject with error                |

**Rationale**: Base64 adds ~33% overhead. 10MB → 13MB payload. Azure Functions has 100MB limit but we want fast responses.

#### File Structure

```
src/image_calibrator/
    mcp_server.py           # MCP server implementation

# Azure Functions artifacts (repo root)
function_app.py             # Azure Functions entry point
host.json                   # Azure Functions host config
```

#### Entry Points

```toml
[project.scripts]
image-calibrator = "image_calibrator.cli.main:main"
image-calibrator-mcp = "image_calibrator.mcp_server:main"
```

#### Trade-offs

| Decision            | Rationale                                         |
| ------------------- | ------------------------------------------------- |
| Base64 first        | Works universally (cloud, local, any client)      |
| Stateless HTTP      | Better scalability for Azure Functions            |
| Single file         | Simplicity; can refactor later if needed          |
| Optional `mcp` dep  | Core library stays light                          |
| Return base64 image | Self-contained response, no filesystem dependency |
| Defer URL support   | Avoid `httpx` dependency for now                  |

#### Dependencies

- Phase 3.5 complete ✅

---

### Phase 5: Azure Deployment (Future)

Deploy `mcp_server.py` as a self-hosted MCP server on Azure Functions (Flex Consumption) via `azd up`. Goal: anyone can clone the repo and spin up their own Function to use with Azure AI Foundry agents, Gemini, ChatGPT, etc.

#### Architecture Decision (2026-02-06)

**Self-hosted MCP server** (custom handler), not Functions MCP extension.

| Consideration     | Self-hosted (chosen)                                 | MCP Extension                                      |
| ----------------- | ---------------------------------------------------- | -------------------------------------------------- |
| Code changes      | None — existing `mcp_server.py` runs as-is           | Must rewrite tool in `@app.generic_trigger` syntax |
| Tool definition   | Single source (`mcp_server.py`)                      | Duplicated in Functions-specific format            |
| Local dev         | `python -m image_calibrator.mcp_server` (stdio/HTTP) | `func start` only                                  |
| Portability       | Same code: VS Code, local HTTP, Azure                | Azure Functions only                               |
| Extension bundle  | Standard                                             | Experimental                                       |
| AI Foundry compat | ✅ Same endpoint                                     | ✅ Same endpoint                                   |
| `azd up`          | ✅                                                   | ✅                                                 |

**Rationale**: The MCP server already exists, is tested, and supports both stdio and HTTP transports. The extension approach would require rewriting the tool definition in a different syntax with no functional benefit. Self-hosted is the canonical Microsoft-recommended path for existing MCP SDK servers.

**Reference**: [Azure-Samples/mcp-sdk-functions-hosting-python](https://github.com/Azure-Samples/mcp-sdk-functions-hosting-python)

#### Hosting Model

```
Azure Functions (Flex Consumption)
    └── Custom Handler
        └── python -m image_calibrator.mcp_server --http
            └── FastMCP (streamable-http, stateless)
                └── calibrate_image tool
                    └── calibrate() from core library
```

- Functions host receives HTTP → proxies to custom handler (MCP server process)
- `configurationProfile: "mcp-custom-handler"` auto-configures proxying, routes, route prefix
- Flex Consumption: pay-per-use, auto-scale, 0 cost at rest
- Built-in auth via App Service (Entra ID) — implements MCP authorization spec

#### Repo Layout (Monorepo with Boundary)

```
image_calibrator/                 ← repo root
├── src/                          ← SDK + CLI (unchanged)
├── tests/                        ← SDK tests (unchanged)
├── infra/                        ← Azure IaC (new)
│   ├── main.bicep                ← Subscription-scoped entry point
│   ├── abbreviations.json        ← Resource name abbreviations
│   └── app/
│       ├── mcp.bicep             ← Function App (Flex Consumption)
│       ├── vnet.bicep            ← Optional VNet
│       ├── functionapp-PrivateEndpoint.bicep
│       ├── entra.bicep
│       ├── storage-PrivateEndpoint.bicep
│       └── rbac.bicep            ← Role assignments
├── azure.yaml                    ← azd service manifest
├── host.json                     ← Functions host config (update)
├── local.settings.json           ← Local dev settings (existing)
└── requirements.txt              ← Azure deployment dependencies (update)
```

The `infra/` directory is self-contained. The SDK knows nothing about Azure. Someone who just wants the library ignores `infra/`.

#### Tasks

- [x] **5.1** Update `host.json` to use `mcp-custom-handler` configuration profile
- [x] **5.2** Create `azure.yaml` (azd service definition)
- [x] **5.3** Create `infra/main.bicep` (resource group, storage, app plan, function app, monitoring)
- [x] **5.4** Create `infra/app/mcp.bicep` (Flex Consumption function app with custom handler)
- [x] **5.5** Create `infra/app/rbac.bicep` (managed identity role assignments)
- [x] **5.6** Update `requirements.txt` for deployment dependencies (opencv-python-headless)
- [x] **5.7** Remove obsolete `azure_functions/` directory and `function.json`
- [x] **5.8** Add `.vscode/mcp.json` for local + remote server testing
- [ ] **5.9** Test `func start` locally with Azurite
- [ ] **5.10** Test `azd up` end-to-end deployment
- [ ] **5.11** Verify AI Foundry agent can call deployed MCP endpoint

#### `host.json` (target)

```json
{
  "version": "2.0",
  "configurationProfile": "mcp-custom-handler",
  "customHandler": {
    "description": {
      "defaultExecutablePath": "python",
      "arguments": ["-m", "image_calibrator.mcp_server", "--http"]
    },
    "http": {
      "DefaultAuthorizationLevel": "anonymous"
    },
    "port": 8000
  }
}
```

Using `configurationProfile: "mcp-custom-handler"` auto-sets:

- `http.enableProxying` → `true`
- `http.routes` → `[{ "route": "{*route}" }]`
- `extensions.http.routePrefix` → `""`

#### `azure.yaml` (target)

```yaml
name: image-calibrator
metadata:
  template: image-calibrator-mcp@0.0.1
services:
  mcp:
    project: .
    language: python
    host: function
```

#### Authentication

| Mode         | Mechanism                           | Use case                                 |
| ------------ | ----------------------------------- | ---------------------------------------- |
| Entra ID     | Built-in auth (Easy Auth)           | Default; AI Foundry agents, VS Code      |
| Function key | Azure Functions key in header/query | External AI platforms, non-OAuth clients |
| Anonymous    | No auth                             | Local dev/test only                      |

Default auth is Entra ID. Use function keys only when clients cannot complete OAuth.

#### OpenCV Deployment Note

Azure Functions requires `opencv-python-headless` (no GUI dependencies). The `requirements.txt` used for deployment should list this instead of `opencv-python`. The `pyproject.toml` continues to use `opencv-python` for local dev with debug visualization.

#### Trade-offs

| Decision                            | Rationale                                                |
| ----------------------------------- | -------------------------------------------------------- |
| Self-hosted over MCP extension      | No code duplication; server already exists and works     |
| Flex Consumption plan               | Pay-per-use, auto-scale, ideal for bursty MCP tool calls |
| Monorepo with `infra/` boundary     | One repo, clear separation, no version coordination      |
| No CI/CD in Phase 5                 | Manual `azd up` is sufficient; CI/CD is Phase 6 material |
| No API Management                   | Overkill for "everyone deploys their own" model          |
| VNet optional                       | `azd env set VNET_ENABLED true` for network isolation    |
| `opencv-python-headless` for deploy | No X11/GUI deps on Linux Function host                   |

#### Dependencies

- Phase 4 complete ✅

#### Success Criteria

- `azd up` provisions Function App and deploys MCP server in under 5 minutes
- `azd down` cleans up all resources
- MCP endpoint responds to `calibrate_image` tool call via HTTP
- AI Foundry agent can invoke the tool successfully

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
