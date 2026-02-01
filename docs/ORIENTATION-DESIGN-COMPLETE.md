# Orientation Correction — Documentation Complete ✅

## What Was Done

All design and specification work for orientation correction is now documented.

## Documents Created

### 1. [`docs/orientation-correction.md`](../docs/orientation-correction.md)

#### Full design specification

Contains:

- Problem statement (180° rotational symmetry)
- Root cause analysis (corner ordering ambiguity)
- Solution strategy (post-sampling validation)
- Complete data flow diagrams
- Function signatures for `validate_patch_order()` and `flip_corners_180()`
- Updated `calibrate()` pipeline logic
- Error handling specification
- Testing strategy (unit tests + notebook validation)
- Open questions and trade-offs

### 2. [`docs/phase1-orientation-design.md`](../docs/phase1-orientation-design.md)

#### Quick reference summary

Contains:

- Context and key design decisions
- Implementation plan (what to build)
- Success metrics
- Next steps
- Links to all related documents

### 3. [`.github/instructions/calibrate.instructions.md`](.github/instructions/calibrate.instructions.md)

#### Pipeline implementation rules

Contains:

- Step-by-step pipeline logic
- Orientation correction integration
- Error handling hierarchy
- Logging conventions
- `CalibrationResult` structure
- Testing requirements

## Documents Updated

### 1. [`docs/project-plan.md`](../docs/project-plan.md)

- Added task **1.7**: Implement orientation correction
- Updated success criteria to include orientation validation
- Added "Phase 1 Findings" section documenting the 180° ambiguity issue
- Updated deliverables to include orientation correction design doc

### 2. [`.github/instructions/detection.instructions.md`](.github/instructions/detection.instructions.md)

- Added "Orientation Validation" section
- Specified expected brightness order
- Documented `validate_patch_order()` function
- Documented `flip_corners_180()` function
- Added orientation state table

### 3. [`README.md`](../README.md)

- Added "Documentation" section with organized links
- Listed all design documents
- Listed all implementation instruction files

## Summary of Design

### The Problem

Rectangular cards have 180° rotational symmetry → corner detection can't distinguish upright from upside-down → patches sampled in wrong order → severe overcorrection.

### The Solution

**Deterministic orientation validation**:

1. Sample patches at fixed positions
2. Check if brightness is ascending (Platinum < Off-White < White)
3. If descending → flip corners and re-sample
4. If ambiguous → raise error

### Key Decisions

- ✅ **Deterministic** (not brute-force rotation search)
- ✅ **Post-sampling validation** (patch RGB values are ground truth)
- ✅ **Phase 1 scope**: 180° only (defer 90° rotation to Phase 2)
- ✅ **Fail loudly** on ambiguous brightness (don't guess)

### What's Next

1. Implement functions in `detection.py` and `calibrate.py`
2. Write unit tests
3. Validate in notebook on sample images
4. Document results

---

## Files to Implement (When Ready for Code)

### `src/image_calibrator/detection.py`

Add two new functions:

```python
def validate_patch_order(patches: list[PatchMeasurement]) -> tuple[bool, str]
def flip_corners_180(corners: list[tuple[int, int]]) -> list[tuple[int, int]]
```

### `src/image_calibrator/calibrate.py`

Update `calibrate()` function to:

1. Call `validate_patch_order()` after initial sampling
2. Handle "flipped" case (flip corners, re-sample)
3. Handle "ambiguous" case (raise `CalibrationError`)
4. Log orientation corrections

### `tests/test_detection.py`

Add tests for:

- `test_validate_patch_order_ascending()`
- `test_validate_patch_order_descending()`
- `test_validate_patch_order_ambiguous()`
- `test_flip_corners_180()`

### `tests/test_calibrate.py`

Add test for:

- `test_calibrate_with_180_flip()`

### `notebooks/exploration.ipynb`

Add validation cells:

1. Test `validate_patch_order()` on all samples
2. Demonstrate before/after for flipped cards
3. Re-run batch validation with orientation correction

---

## All Documentation Files

```text
docs/
├── project-plan.md                    ← UPDATED (Phase 1 tasks + findings)
├── orientation-correction.md          ← NEW (full design spec)
└── phase1-orientation-design.md       ← NEW (summary + next steps)

.github/instructions/
├── conventions.instructions.md        (unchanged)
├── workflow.instructions.md           (unchanged)
├── detection.instructions.md          ← UPDATED (orientation validation section)
├── correction.instructions.md         (unchanged)
└── calibrate.instructions.md          ← NEW (pipeline orchestration)

README.md                              ← UPDATED (documentation links)
```

---

## Ready to Proceed?

All architectural decisions are documented. When you're ready to implement:

1. Review the design documents for any questions
2. Start with `detection.py` functions (simpler, no dependencies)
3. Then update `calibrate.py` pipeline
4. Write tests
5. Validate in notebook

Or, if you want to validate the design first in the notebook with prototype code, that's also a valid next step.
