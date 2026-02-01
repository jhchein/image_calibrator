# Calibration Card v2.0

ArUco marker-based calibration card for Image Calibrator.

## Contents

| File                            | Description                             |
| ------------------------------- | --------------------------------------- |
| `calibration_card.html`         | Printable A4 template                   |
| `aruco_0.png` ... `aruco_3.png` | ArUco marker images (4×4_50 dictionary) |

## Printing Instructions

1. Open `calibration_card.html` in a web browser
2. Print at **100% scale** (do not select "fit to page")
3. Paper size: A4
4. Paper type: Plain (matte preferred over glossy)

## Card Layout

```text
┌─────────────────────────────────────┐
│  [ID 0]                    [ID 1]  │
│   50mm                      50mm   │
│                                     │
│        ┌───┬───┬───┬───┬───┐       │
│        │Blk│DkG│Mid│LtG│Wht│       │
│        │28 │28 │28 │28 │28 │       │
│        └───┴───┴───┴───┴───┘       │
│                                     │
│        ┌────┬────┬────┬────┐       │
│        │Warm│Cool│Tan │Slat│       │
│        │ 40 │ 40 │ 40 │ 40 │       │
│        └────┴────┴────┴────┘       │
│                                     │
│  [ID 2]                    [ID 3]  │
│   50mm                      50mm   │
└─────────────────────────────────────┘
```

## Marker Specifications

- Dictionary: `cv2.aruco.DICT_4X4_50`
- IDs: 0 (top-left), 1 (top-right), 2 (bottom-left), 3 (bottom-right)
- Size: 50mm × 50mm

## Patch Reference Values (sRGB)

### Neutral Scale

| Patch      | RGB             |
| ---------- | --------------- |
| Black      | (30, 30, 30)    |
| Dark Gray  | (90, 90, 90)    |
| Mid Gray   | (128, 128, 128) |
| Light Gray | (192, 192, 192) |
| White      | (255, 255, 255) |

### Color References

| Patch | RGB             | Notes                  |
| ----- | --------------- | ---------------------- |
| Warm  | (230, 150, 80)  | Orange/warm reference  |
| Cool  | (80, 180, 200)  | Cyan/cool reference    |
| Tan   | (200, 175, 145) | Neutral-warm skin tone |
| Slate | (140, 155, 175) | Neutral-cool reference |

**Note**: Gray values are reliable sRGB reference. Color values are nominal—actual printed colors will vary by printer. For precise color calibration, measure printed patches with a colorimeter.

## History

- **v2.0** (2026-02-01): ArUco marker design. Replaces edge-based detection approach.
- **v1.0**: Original white card with gray patches (edge detection failed on 73% of images).
