````instructions
# Engineering Workflow Instructions

## Source Control (Git)

- **Branching**:
  - `feature/<topic>`: New capabilities.
  - `fix/<topic>`: Bug fixes.
  - `chore/<topic>`: Maintenance/Dependencies.
  - One branch per coherent change set.
- **Commits**:
  - **Cadence**: 1-3 commits per small feature, 3-7 per medium feature.
  - **Boundaries**: Scaffolding -> Core Behavior -> Tests/Docs.
  - **Messages**: Conventional (`feat:`, `fix:`, `chore:`, `docs:`, `test:`).
  - **Plan**: Always propose a commit plan before finalizing changes.

## Local Development

- **Tooling**: Use `uv` for dependency management and local execution.
- **Python**: 3.12+ (see `.python-version`)
- **Dependencies**: OpenCV, NumPy, Pillow

### Running the Tool

```bash
# Install in development mode
uv pip install -e .

# Run calibration on an image
python -m image_calibrator <image_path>

# Run with debug output
python -m image_calibrator <image_path> --debug
````

### Testing

```bash
# Run unit tests
pytest tests/

# Run detection validation on samples
python -m image_calibrator.validate samples/
```

## Deployment & Environments

**Phase 1:** Validation only — test detection on existing images.

**Phase 2-3:** Core library and CLI.

**Phase 4:** MCP server wrapper.

**Phase 5 (Future):** Azure Functions deployment.

```

```
