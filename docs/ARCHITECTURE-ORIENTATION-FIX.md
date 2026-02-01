# Orientation Fix - Architecture Summary

## Status: Ready for Implementation

This document captures the clean architecture for fixing the 180° orientation bug.

---

## The Bug (Root Cause)

**File**: `src/image_calibrator/detection.py`

**Problem**: `sample_patches()` hardcodes patch identities to positions:

```python
patch_configs = [
    ("platinum", 0),   # LEFT third
    ("off_white", 1),  # MIDDLE third
    ("white", 2),      # RIGHT third
]
```

When card is upside-down:

- LEFT contains White (not Platinum)
- RIGHT contains Platinum (not White)
- Labels are wrong → correction fails

---

## The Fix (Option B: Relabel, Don't Re-extract)

### Principle

**Separate concerns**:

1. **Measurement**: Sample RGB from positions (LEFT, MIDDLE, RIGHT)
2. **Identification**: Determine which position contains which patch

### New Architecture

```text
sample_patches(card_image)
    ↓
Returns: [(r,g,b), (r,g,b), (r,g,b)]  # Position-indexed measurements
    ↓
assign_patch_labels(measurements)
    ↓
Check brightness order:
  - Ascending (Pt < OW < W) → labels = ["platinum", "off_white", "white"]
  - Descending (W > OW > Pt) → labels = ["white", "off_white", "platinum"]
  - Neither → raise CalibrationError("ambiguous")
    ↓
Returns: [Pt_patch, OW_patch, W_patch]  # Correctly labeled
```

---

## Implementation Plan

### 1. Update `sample_patches()` in `detection.py`

**Change return type**:

```python
# OLD:
def sample_patches(...) -> tuple[list[PatchMeasurement], Optional[NDArray]]:

# NEW:
def sample_patches(...) -> tuple[list[tuple[int, int, int]], Optional[NDArray]]:
```

**Change logic**:

- Remove hardcoded `patch_configs = [("platinum", 0), ...]`
- Loop through positions 0, 1, 2 without labels
- Return raw RGB tuples: `[(r,g,b), (r,g,b), (r,g,b)]`

---

### 2. Create `assign_patch_labels()` in `detection.py`

**New function**:

```python
def assign_patch_labels(
    measurements: list[tuple[int, int, int]],
) -> list[PatchMeasurement]:
    """Assign patch identities based on brightness order.

    Raises:
        CalibrationError: If brightness order is ambiguous
    """
    brightnesses = [np.mean(rgb) for rgb in measurements]

    if brightnesses[0] < brightnesses[1] < brightnesses[2]:
        identities = ["platinum", "off_white", "white"]  # Correct orientation
    elif brightnesses[0] > brightnesses[1] > brightnesses[2]:
        identities = ["white", "off_white", "platinum"]  # Flipped 180°
    else:
        raise CalibrationError("Ambiguous patch brightness order")

    # Create PatchMeasurement objects with correct labels
    patches = [...]
    patches.sort(key=lambda p: canonical_order[p.name])  # [Pt, OW, W]
    return patches
```

---

### 3. Update `calibrate()` in `calibrate.py`

**Replace this**:

```python
# OLD (broken):
detection, patches, card_image, debug_images = detect_and_sample(image, debug)
is_valid, orientation = validate_patch_order(patches)
if not is_valid:
    if orientation == "flipped":
        corrected_corners = flip_corners_180(detection.card_corners)
        card_image = extract_card(image, corrected_corners)
        patches, _ = sample_patches(card_image)
```

**With this**:

```python
# NEW (clean):
detection = detect_card(image, debug=debug)
card_image = extract_card(image, detection.card_corners)
measurements, _ = sample_patches(card_image, debug=debug)
patches = assign_patch_labels(measurements)  # Handles orientation automatically
```

---

### 4. Remove Dead Code

**Delete these functions**:

- ❌ `validate_patch_order()` in `detection.py`
- ❌ `flip_corners_180()` in `detection.py`
- ❌ `detect_and_sample()` wrapper (if present)

**Delete these tests**:

- ❌ `test_validate_patch_order_*()` in `tests/test_detection.py`
- ❌ `test_flip_corners_180_*()` in `tests/test_detection.py`

---

### 5. Update Tests

**New tests in `tests/test_detection.py`**:

```python
def test_sample_patches_returns_raw_measurements():
    # Verify return type is list of RGB tuples

def test_assign_patch_labels_correct_orientation():
    # Input: ascending brightnesses
    # Expected: ["platinum", "off_white", "white"]

def test_assign_patch_labels_flipped_orientation():
    # Input: descending brightnesses
    # Expected: ["white", "off_white", "platinum"] → sorted to [Pt, OW, W]

def test_assign_patch_labels_ambiguous():
    # Input: non-monotonic brightnesses
    # Expected: CalibrationError raised
```

**Update tests in `tests/test_calibrate.py`**:

```python
def test_calibrate_with_flipped_card():
    # Mock card image with reversed patches
    # Verify calibration succeeds without re-extraction
```

---

## Documentation Updates

### Replace Files

1. **`docs/orientation-correction.md`**
   - Replace with `docs/orientation-correction-v2.md`

2. **`.github/instructions/detection.instructions.md`**
   - Replace with `.github/instructions/detection.instructions.v2.md`

3. **`.github/instructions/calibrate.instructions.md`**
   - Replace with `.github/instructions/calibrate.instructions.v2.md`

---

## Why This Works

| Aspect          | Old (Broken)                           | New (Fixed)                 |
| --------------- | -------------------------------------- | --------------------------- |
| **Measurement** | Hardcoded labels to positions          | Position-indexed, no labels |
| **Orientation** | Corner flipping + re-extraction        | Brightness-based relabeling |
| **Complexity**  | 3 functions, conditional re-extraction | 2 functions, single pass    |
| **Correctness** | Failed (see bug report)                | Handles both orientations   |

---

## Edge Cases Handled

✅ **Correctly oriented card**: Ascending brightness → normal labels  
✅ **Upside-down card**: Descending brightness → reversed labels  
✅ **Overexposed card**: All patches ~255 → ambiguous error  
✅ **Underexposed card**: All patches ~0 → ambiguous error  
✅ **Extreme color cast**: Usually preserves relative order, else ambiguous error

---

## Phase 1 Validation

**Success Criteria**: Detection rate ≥ 90%

**Current**: 30.8% (16 of 52 images)

- 36 failures: "card_not_found" (detection issue, not orientation)
- 1 ambiguous orientation (lighting issue)

**Expected After Fix**:

- Orientation errors → 0 (handled automatically)
- Detection failures → unchanged (different problem)
- **Next step**: Investigate detection algorithm if failures persist

---

## Ready for Developer

All architecture decisions documented. No ambiguity. Implementation is straightforward code refactoring following the contracts above.

**Execution Mode**: Implement changes per this architecture.
