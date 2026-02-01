# Copilot Instructions

## Core Identity

- **Image Calibrator**: Tool for normalizing images using a reference color card.
- **Goal**: Reduce lighting/color uncertainty for downstream LLM vision model evaluation of clothing colors.
- **Use Case**: Preprocessing step for 12-season style recommender (evaluating temperature, lightness, chroma, patterns, texture).
- **Stack (Phase 1)**: Python, OpenCV, NumPy, CLI.
- **Stack (Future)**: MCP server, Azure Functions.

## Master Guardrails (Constitutional)

These rules govern how Copilot operates when implementing this project:

- Consult `docs/project-plan.md` before proposing architectural changes.
- Follow conventions in `.github/instructions/conventions.instructions.md`.
- Do not invent new scope; implement what is documented.
- When uncertain, ask before proceeding.
- Respect the phase boundaries (Phase 1 is validation; defer implementation until validated).
- When using Python do not run notebook cells, else the kernel can't be restarted anymore.
- When executing Python, use `uv`.
- Follow a test driven approach to ensure high code quality.

## Source of Truth

Treat `docs/project-plan.md` as authoritative for design decisions and phasing.

- **Project Plan**: [docs/project-plan.md](docs/project-plan.md)
- **README**: [README.md](README.md)

## Implementation & Workflow

For code changes, workflow rules, and Git operations, reference [workflow instructions](.github/instructions/workflow.instructions.md).

For conventions, naming, and directory layout, reference [conventions instructions](.github/instructions/conventions.instructions.md).

_Specific implementation details are governed by path-scoped rules in `.github/instructions/`._
