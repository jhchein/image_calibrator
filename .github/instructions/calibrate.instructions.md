---
applyTo: ["src/image_calibrator/calibrate.py", "tests/test_calibrate.py"]
---

# Calibration Pipeline Instructions

## Purpose

Orchestrate the full calibration workflow: detect card → sample patches → assign labels → compute correction → apply normalization.

## Pipeline Flow

```
Input Image (BGR numpy array)
    ↓
detect_card(image) → DetectionResult
    ↓
extract_card(image, corners) → card_image (800×566)
    ↓
sample_patches(card_image) → measurements [(r,g,b), (r,g,b), (r,g,b)]
    ↓
assign_patch_labels(measurements) → patches [Pt, OW, W]
    ↓
compute_correction(patches) → CorrectionParams
    ↓
apply_correction(image, correction) → normalized_image
    ↓
CalibrationResult(success=True, normalized_image=...)
```

## Function: `calibrate()`

**Signature**:
```python
def calibrate(
    image: NDArray[np.uint8],
    debug: bool = False,
) -> CalibrationResult:
    """Full calibration pipeline with automatic orientation handling.
    
    Args:
        image: Input image as BGR numpy array
        debug: If True, include debug information
    
    Returns:
        CalibrationResult with normalized image or error information
    """
```

**Implementation**:
```python
def calibrate(image: NDArray[np.uint8], debug: bool = False) -> CalibrationResult:
    try:
        # Step 1: Detect card
        logger.info("Detecting reference card...")
        detection = detect_card(image, debug=debug)
        
        # Step 2: Extract perspective-corrected card
        card_image = extract_card(image, detection.card_corners)
        logger.info(f"Card detected with confidence {detection.confidence:.3f}")
        
        # Step 3: Sample RGB measurements (position-indexed, no labels)
        measurements, patches_debug = sample_patches(card_image, debug=debug)
        
        # Step 4: Assign semantic labels based on brightness order
        #         This automatically handles 180° rotation
        patches = assign_patch_labels(measurements)
        
        for patch in patches:
            logger.debug(f"  {patch.name}: measured={patch.measured_rgb}, expected={patch.expected_rgb}")
        
        # Step 5: Compute correction parameters
        logger.info("Computing correction parameters...")
        correction = compute_correction(patches)
        
        if correction.warnings:
            logger.warning(f"Correction warnings: {correction.warnings}")
        if correction.color_cast:
            logger.info(f"Detected color cast: {correction.color_cast}")
        
        # Step 6: Apply correction to original image
        logger.info("Applying correction...")
        normalized = apply_correction(image, correction)
        
        logger.info("Calibration complete")
        
        return CalibrationResult(
            success=True,
            normalized_image=normalized,
            detection=detection,
            patches=patches,
            correction=correction,
        )
    
    except CardNotFoundError as e:
        logger.error(f"Card not found: {e.message}")
        return CalibrationResult(
            success=False,
            error="card_not_found",
            details=e.details,
        )
    
    except CalibrationError as e:
        logger.error(f"Calibration error: {e.message}")
        return CalibrationResult(
            success=False,
            error="calibration_error",
            details=e.details,
        )
    
    except Exception as e:
        logger.exception("Unexpected error during calibration")
        return CalibrationResult(
            success=False,
            error="internal_error",
            details=str(e),
        )
```

---

## Orientation Handling

**Automatic**: Handled transparently by `assign_patch_labels()`

No manual intervention needed:
- ✅ Correctly oriented card → labels assigned normally
- ✅ Upside-down card → labels assigned in reverse
- ❌ Ambiguous lighting → raises `CalibrationError`

**Removed logic**:
- ❌ Manual `validate_patch_order()` call
- ❌ Corner flipping with `flip_corners_180()`
- ❌ Re-extraction after orientation check
- ❌ Secondary validation after correction

**Rationale**: Orientation is a labeling problem, not an extraction problem. Fix it by assigning correct labels to measurements.

---

## Error Handling

### `CardNotFoundError`
**Cause**: No rectangle matching card criteria found
**Action**: Return `CalibrationResult(success=False, error="card_not_found")`
**User guidance**: Check card visibility, contrast, lighting

### `CalibrationError` (Ambiguous Orientation)
**Cause**: Patch brightnesses neither ascending nor descending
**Example**: Pt=219, OW=220, W=200
**Action**: Return `CalibrationResult(success=False, error="calibration_error")`
**Details**: Include measured brightnesses in error message
**User guidance**: Re-photograph with better lighting

### Generic Exception
**Cause**: Unexpected internal error
**Action**: Return `CalibrationResult(success=False, error="internal_error")`
**Details**: Include exception message

---

## Function: `calibrate_file()`

**Purpose**: Convenience wrapper for file-based calibration

**Signature**:
```python
def calibrate_file(
    image_path: Union[str, Path],
    output_path: Optional[Union[str, Path]] = None,
    debug: bool = False,
) -> CalibrationResult:
    """Calibrate image from file path.
    
    Args:
        image_path: Path to input image
        output_path: Optional path to save normalized image
        debug: If True, include debug information
    
    Returns:
        CalibrationResult
    """
```

**Implementation**:
```python
def calibrate_file(
    image_path: Union[str, Path],
    output_path: Optional[Union[str, Path]] = None,
    debug: bool = False,
) -> CalibrationResult:
    image_path = Path(image_path)
    
    # Load image
    image = cv2.imread(str(image_path))
    if image is None:
        return CalibrationResult(
            success=False,
            error="file_not_found",
            details=f"Could not load image: {image_path}",
        )
    
    # Run calibration
    result = calibrate(image, debug=debug)
    
    # Save output if requested and successful
    if result.success and output_path is not None:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(output_path), result.normalized_image)
        logger.info(f"Saved calibrated image to: {output_path}")
    
    return result
```

---

## Testing Requirements

### Integration Tests

**Test: Correctly oriented card**
```python
def test_calibrate_correct_orientation():
    # Card with patches: Pt(left), OW(middle), W(right)
    # Expected: brightnesses ascending, labels assigned correctly
    assert result.success
    assert result.patches[0].name == "platinum"
    assert result.patches[2].name == "white"
```

**Test: Upside-down card (180° rotation)**
```python
def test_calibrate_flipped_orientation():
    # Card with patches: W(left), OW(middle), Pt(right)
    # Expected: brightnesses descending, labels reversed automatically
    assert result.success
    assert result.patches[0].name == "platinum"  # Still in canonical order
    assert result.patches[2].name == "white"
```

**Test: Ambiguous lighting**
```python
def test_calibrate_ambiguous_orientation():
    # Mock patches with non-monotonic brightnesses
    # Expected: CalibrationError raised
    assert not result.success
    assert result.error == "calibration_error"
    assert "ambiguous" in result.details.lower()
```

---

## Removed Components

- ❌ `validate_patch_order()` - Functionality moved to `assign_patch_labels()`
- ❌ `flip_corners_180()` - Not needed (relabel instead of re-extract)
- ❌ Orientation correction loop in `calibrate()` - Now a single-pass operation
- ❌ `detect_and_sample()` wrapper - Simplified to direct function calls

---

## Logging

**Level: INFO**
- "Detecting reference card..."
- "Card detected with confidence X.XXX"
- "Computing correction parameters..."
- "Detected color cast: {cast}"
- "Applying correction..."
- "Calibration complete"

**Level: WARNING**
- "Correction warnings: {warnings}"

**Level: DEBUG**
- Per-patch measurements

**Level: ERROR**
- Error conditions with context
