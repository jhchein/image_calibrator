# Image Calibrator

A Python tool for normalizing images using a reference color card, designed to reduce lighting and color uncertainty for downstream LLM vision model evaluation.

## Purpose

When evaluating clothing colors (hue, chroma, lightness) with vision LLMs as part of a 12-season style recommender, lighting variations introduce uncertainty. This tool:

1. Detects a reference color card in the image
2. Measures the captured color values of known reference patches
3. Applies corrections (white balance, grey neutralization, tone curve)
4. Outputs a normalized sRGB image suitable for consistent LLM evaluation

## Reference Card

The current reference card is A4 landscape format with three vertical regions:

| Region | Color     | Hex     | RGB             |
| ------ | --------- | ------- | --------------- |
| Left   | Platinum  | #B3B3B3 | (179, 179, 179) |
| Middle | Off-White | #F2F2F2 | (242, 242, 242) |
| Right  | White     | #FFFFFF | (255, 255, 255) |

The three-point grey ramp enables:

- Brightness/exposure correction
- Color cast detection and removal
- Tone curve calibration

## Architecture

```
┌─────────────────────────────────────────┐
│           MCP Server / CLI              │  ← Interface layer
├─────────────────────────────────────────┤
│         Calibration Library             │  ← Core logic (Python)
│  ┌─────────────┬──────────────────────┐ │
│  │  Detection  │  Color Correction    │ │
│  │  (OpenCV)   │  (NumPy)             │ │
│  └─────────────┴──────────────────────┘ │
└─────────────────────────────────────────┘
```

## Status

🚧 **Phase 1: Validation** — Currently validating detection approach on existing image dataset.

See [docs/project-plan.md](docs/project-plan.md) for detailed project plan and architecture.

## Installation

```bash
# Clone the repository
git clone <repo-url>
cd image_calibrator

# Install with uv (recommended)
uv pip install -e .

# Or with pip
pip install -e .
```

## Usage

### Python API

```python
from image_calibrator import calibrate_file

result = calibrate_file("photo.jpg")
if result.success:
    # result.normalized_image is a numpy array (sRGB uint8)
    cv2.imwrite("normalized.jpg", result.normalized_image)
else:
    print(f"Calibration failed: {result.error}")
```

### CLI

```bash
# Calibrate and save
image-calibrator photo.jpg -o normalized.jpg

# Get JSON metadata
image-calibrator photo.jpg --json

# Debug mode (saves intermediate visualizations)
image-calibrator photo.jpg -o normalized.jpg --debug
```

## Development

```bash
# Install dev dependencies
uv pip install -e ".[dev]"

# Run tests
pytest tests/

# Run validation notebook
jupyter lab notebooks/exploration.ipynb
```

## Project Structure

```
image_calibrator/
├── src/image_calibrator/    # Core library
│   ├── detection.py         # Card detection (OpenCV)
│   ├── correction.py        # Color correction (NumPy)
│   └── calibrate.py         # Pipeline orchestration
├── notebooks/               # Jupyter notebooks for experimentation
├── samples/                 # Test images (gitignored)
├── tests/                   # Unit tests
└── docs/                    # Documentation
```

## Documentation

### Project Documentation

- [**Project Plan**](docs/project-plan.md) — Phased development roadmap and architecture
- [**Orientation Correction Design**](docs/orientation-correction.md) — Handling 180° card rotation
- [**Phase 1 Design Summary**](docs/phase1-orientation-design.md) — Orientation validation updates

### Implementation Instructions

Detailed specifications for each module (in `.github/instructions/`):

- [Conventions](. github/instructions/conventions.instructions.md) — Naming, structure, commit conventions
- [Workflow](.github/instructions/workflow.instructions.md) — Git workflow and development process
- [Detection](.github/instructions/detection.instructions.md) — Card detection, sampling, orientation validation
- [Correction](.github/instructions/correction.instructions.md) — Color correction algorithms
- [Calibration](.github/instructions/calibrate.instructions.md) — Pipeline orchestration

## License

_TBD_
