#!/usr/bin/env python3
"""Probe script to validate ArUco marker detection on sample images.

Usage:
    uv run python scripts/probe_aruco.py <image_or_folder>
    uv run python scripts/probe_aruco.py samples/
    uv run python scripts/probe_aruco.py samples/test1.jpg

Output:
    - Console: Detection results per image
    - output/probe/: Annotated images with detected markers
"""

import sys
from pathlib import Path

import cv2
import numpy as np

# ArUco configuration (must match card design)
ARUCO_DICT = cv2.aruco.DICT_4X4_50
MARKER_IDS = {0: "top-left", 1: "top-right", 2: "bottom-left", 3: "bottom-right"}


def detect_markers(image: np.ndarray) -> dict:
    """Detect ArUco markers in image.

    Returns dict with:
        - ids: list of detected marker IDs
        - corners: dict mapping ID -> 4 corner points
        - count: number of markers detected
    """
    aruco_dict = cv2.aruco.getPredefinedDictionary(ARUCO_DICT)
    parameters = cv2.aruco.DetectorParameters()
    detector = cv2.aruco.ArucoDetector(aruco_dict, parameters)

    corners, ids, rejected = detector.detectMarkers(image)

    result = {"ids": [], "corners": {}, "count": 0, "rejected_count": len(rejected)}

    if ids is not None:
        result["count"] = len(ids)
        for i, marker_id in enumerate(ids.flatten()):
            result["ids"].append(int(marker_id))
            result["corners"][int(marker_id)] = corners[i][0].tolist()

    return result


def annotate_image(image: np.ndarray, detection: dict) -> np.ndarray:
    """Draw detected markers on image copy."""
    annotated = image.copy()

    # Draw each detected marker
    for marker_id, corners in detection["corners"].items():
        pts = np.array(corners, dtype=np.int32)

        # Draw marker outline
        cv2.polylines(annotated, [pts], True, (0, 255, 0), 3)

        # Draw corner points
        for j, pt in enumerate(pts):
            color = (0, 0, 255) if j == 0 else (255, 0, 0)  # Red for first corner
            cv2.circle(annotated, tuple(pt), 8, color, -1)

        # Label with ID
        center = pts.mean(axis=0).astype(int)
        label = f"ID {marker_id}"
        cv2.putText(annotated, label, tuple(center), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 255, 0), 3)

    return annotated


def process_image(image_path: Path, output_dir: Path) -> dict:
    """Process single image and return detection result."""
    image = cv2.imread(str(image_path))
    if image is None:
        return {"error": f"Could not load {image_path}"}

    detection = detect_markers(image)

    # Save annotated image
    annotated = annotate_image(image, detection)
    output_path = output_dir / f"{image_path.stem}_detected.jpg"
    cv2.imwrite(str(output_path), annotated)

    return {
        "file": image_path.name,
        "detected": detection["count"],
        "ids": sorted(detection["ids"]),
        "missing": sorted(set(MARKER_IDS.keys()) - set(detection["ids"])),
        "rejected_candidates": detection["rejected_count"],
        "output": str(output_path),
    }


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    input_path = Path(sys.argv[1])
    output_dir = Path("output/probe")
    output_dir.mkdir(parents=True, exist_ok=True)

    # Collect image files
    if input_path.is_dir():
        image_files = sorted(p for p in input_path.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    else:
        image_files = [input_path]

    if not image_files:
        print(f"No images found in {input_path}")
        sys.exit(1)

    # Process each image
    print(f"Processing {len(image_files)} image(s)...\n")

    results = []
    for img_path in image_files:
        result = process_image(img_path, output_dir)
        results.append(result)

        # Console output
        if "error" in result:
            print(f"❌ {result['error']}")
        elif result["detected"] == 4:
            print(f"✅ {result['file']}: All 4 markers detected")
        elif result["detected"] > 0:
            print(f"⚠️  {result['file']}: {result['detected']}/4 detected (missing: {result['missing']})")
        else:
            print(f"❌ {result['file']}: No markers detected")

    # Summary
    print(f"\n{'=' * 50}")
    full_detect = sum(1 for r in results if r.get("detected") == 4)
    partial = sum(1 for r in results if 0 < r.get("detected", 0) < 4)
    failed = sum(1 for r in results if r.get("detected", 0) == 0)

    print(f"Results: {full_detect} full, {partial} partial, {failed} failed")
    print(f"Annotated images saved to: {output_dir}/")


if __name__ == "__main__":
    main()
