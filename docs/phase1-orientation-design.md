# Phase 1 Design Updates

## Context

During Phase 1 validation, we discovered that rectangular reference cards have **180° rotational symmetry**, causing corner detection to be ambiguous. This results in patches being sampled in reverse order when cards are photographed upside-down, leading to severe overcorrection.

## Solution

Implement **deterministic orientation validation** using patch brightness ordering as ground truth.

## Documents Updated

| Document                                                                                           | Changes                                                          | Purpose                                                             |
| -------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- | ------------------------------------------------------------------- |
| [`docs/orientation-correction.md`](orientation-correction.md)                                      | **NEW**                                                          | Full design specification for orientation validation and correction |
| [`docs/project-plan.md`](project-plan.md)                                                          | Added task 1.7, updated success criteria, added Phase 1 findings | Track orientation correction work in Phase 1                        |
| [`.github/instructions/detection.instructions.md`](.github/instructions/detection.instructions.md) | Added orientation validation section                             | Specify `validate_patch_order()` and `flip_corners_180()` functions |
| [`.github/instructions/calibrate.instructions.md`](.github/instructions/calibrate.instructions.md) | **NEW**                                                          | Define `calibrate()` pipeline with orientation correction logic     |

## Key Design Decisions

### 1. Deterministic Validation (Not Brute-Force)

**Approach**: Single detection → validate patch order → flip if needed

**Rejected**: Try all 4 rotations and pick best

**Rationale**:

- Deterministic (same input → same output)
- Cheap (one validation check)
- Reliable (patch RGB values are ground truth)
- Simple to debug

### 2. Post-Sampling Validation (Not Pre-Detection)

**Approach**: Sample patches → check brightness → correct if wrong

**Rejected**: Detect card orientation before sampling

**Rationale**:

- Geometric features (corners, edges) cannot distinguish 180° rotation
- Only patch content reveals true orientation
- Re-extraction cost is negligible

### 3. Phase 1 Scope: 180° Only (Defer 90° Rotation)

**In scope**: Handle cards photographed upside-down

**Out of scope**: Handle cards in portrait orientation (90° rotation)

**Rationale**:

- Current samples likely landscape-oriented
- 90° rotation is a detection problem (aspect ratio filter)
- Can be added in Phase 2 without breaking changes
- User guidance ("photograph landscape") is simpler

### 4. Fail Loudly on Ambiguity

**Approach**: Raise `CalibrationError` if patches have similar brightness

**Rejected**: Use original orientation or return warning

**Rationale**:

- Ambiguous orientation → unreliable calibration
- Better to fail explicitly than produce bad results
- Helps identify lighting issues or card placement problems

## Implementation Plan

### 1. New Functions in `detection.py`

```python
def validate_patch_order(patches: list[PatchMeasurement]) -> tuple[bool, str]:
    """Check if patches are in ascending brightness order."""

def flip_corners_180(corners: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Reverse corners to correct 180° flip."""
```

### 2. Updated Pipeline in `calibrate.py`

```python
def calibrate(image, debug=False) -> CalibrationResult:
    # 1. Detect and sample
    detection, patches, card_image, debug_images = detect_and_sample(image, debug)

    # 2. Validate orientation
    is_valid, orientation = validate_patch_order(patches)

    # 3. Correct if flipped
    if orientation == "flipped":
        corrected_corners = flip_corners_180(detection.card_corners)
        card_image = extract_card(image, corrected_corners)
        patches, _ = sample_patches(card_image)
        detection.card_corners = corrected_corners

        # Verify correction worked
        is_valid, orientation = validate_patch_order(patches)
        if not is_valid:
            raise CalibrationError("Orientation correction failed")

    elif orientation == "ambiguous":
        raise CalibrationError("Ambiguous patch brightness order")

    # 4. Compute and apply correction
    correction = compute_correction(patches)
    normalized = apply_correction(image, correction)

    return CalibrationResult(...)
```

### 3. Unit Tests

- `test_validate_patch_order_ascending()` — correct orientation
- `test_validate_patch_order_descending()` — 180° flip
- `test_validate_patch_order_ambiguous()` — similar brightness
- `test_flip_corners_180()` — corner reversal
- `test_calibrate_with_180_flip()` — integration test

### 4. Notebook Validation

Add cells to `notebooks/exploration.ipynb`:

1. Test `validate_patch_order()` on all samples
2. Identify which samples are flipped
3. Demonstrate before/after correction for flipped case
4. Re-run batch validation with orientation correction enabled
5. Report how many images required 180° flip

## Success Metrics

After implementation:

- ✅ All detected cards pass orientation validation (or are corrected)
- ✅ Flipped cards produce correct calibration results
- ✅ No regression on already-correct cards
- ✅ Clear logging shows when orientation correction happens

If ambiguous cases are common (>5% of detections), revisit brightness tolerance.

## Next Steps

1. **Implement** functions in `detection.py` and `calibrate.py`
2. **Test** with unit tests
3. **Validate** in notebook on sample images
4. **Document** results in Phase 1 findings

## References

- [Orientation Correction Design](orientation-correction.md) — Full specification
- [Detection Instructions](.github/instructions/detection.instructions.md) — Implementation rules
- [Calibration Instructions](.github/instructions/calibrate.instructions.md) — Pipeline logic
- [Project Plan](project-plan.md) — Phase 1 task tracking
