```instructions
## Naming and Structure Conventions

### Python

- **Package name:** `image_calibrator` (lowercase with underscores)
- **Module names:** lowercase, single words preferred (`detection.py`, `correction.py`)
- **Functions:** `snake_case`
- **Classes:** `PascalCase`
- **Constants:** `UPPER_SNAKE_CASE`

### Files

- **Config:** `config.yaml` (root level, gitignored)
- **Config example:** `config.example.yaml` (committed)
- **Samples:** `samples/` (test images)
- **Project docs:** `docs/` (project plan, decisions)

---

## Directory Layout

```

image_calibrator/
├── pyproject.toml # Project metadata, dependencies
├── README.md # Project overview, usage
│
├── src/
│ └── image_calibrator/
│ ├── **init**.py # Public API exports
│ │
│ │── # ─── CORE LIBRARY ───
│ ├── detection.py # Card detection (contour, perspective)
│ ├── correction.py # Color correction (white balance, tone curve)
│ ├── calibrate.py # Main calibration pipeline
│ ├── models.py # Data classes (CalibrationResult, PatchMeasurement)
│ │
│ │── # ─── CLI ───
│ ├── cli/
│ │ ├── **init**.py
│ │ └── main.py # CLI entry point
│ │
│ │── # ─── MCP SERVER (Future) ───
│ ├── mcp/
│ │ ├── **init**.py
│ │ └── server.py # MCP tool server
│ │
│ └── **main**.py # python -m image_calibrator entry point
│
├── samples/ # Test images with reference card
│
├── scripts/ # Standalone utility scripts
│ └── diagnose_detection.py # Detection diagnostic report generator
│
├── tests/ # Unit tests
│ ├── test_detection.py
│ └── test_correction.py
│
├── output/ # Generated outputs (gitignored)
│ └── debug/ # Detection diagnostics
│
└── docs/
└── project-plan.md # Project plan and decisions

```

---

## Logging Conventions

- Use Python `logging` module
- Levels: DEBUG for detailed steps, INFO for progress, WARNING for anomalies, ERROR for failures
- Include measured values in debug output for calibration transparency

---

## Commit Conventions

- Conventional commits: `feat:`, `fix:`, `docs:`, `refactor:`, `test:`
- Reference project plan phases in commits when relevant

```
