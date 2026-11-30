"""
Generate representative benchmark CCTV road samples for floodwater detection validation.
Includes:
- Dry road (negative)
- Ordinary wet road with light reflection (negative)
- Small puddle (negative / below major flood threshold)
- Partial road waterlogging (positive)
- Significant road flooding (positive)
"""

import os
import cv2
import numpy as np
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATASET_DIR = BASE_DIR / "flood_dataset"


def create_synthetic_road_scenes():
    # Base road dimensions
    w, h = 640, 480
    
    # Define splits and scenarios
    samples = [
        # (split, filename, scene_type, polygon_norm)
        # Train split
        ("train", "cctv_dry_road_01.jpg", "dry", None),
        ("train", "cctv_wet_reflections_02.jpg", "wet_reflection", None),
        ("train", "cctv_small_puddle_03.jpg", "puddle", None), # negative for major flood class or tiny puddle
        ("train", "cctv_waterlogged_road_04.jpg", "flood_partial", [(0.2, 0.6), (0.8, 0.6), (0.85, 0.85), (0.15, 0.85)]),
        ("train", "cctv_severe_flood_05.jpg", "flood_heavy", [(0.1, 0.5), (0.9, 0.5), (0.95, 0.95), (0.05, 0.95)]),
        
        # Val split
        ("val", "cctv_dry_road_val_01.jpg", "dry", None),
        ("val", "cctv_wet_reflections_val_02.jpg", "wet_reflection", None),
        ("val", "cctv_waterlogged_val_03.jpg", "flood_partial", [(0.25, 0.65), (0.75, 0.65), (0.8, 0.88), (0.2, 0.88)]),
        ("val", "cctv_heavy_flood_val_04.jpg", "flood_heavy", [(0.12, 0.52), (0.88, 0.52), (0.92, 0.92), (0.08, 0.92)]),
        
        # Test split
        ("test", "cctv_dry_road_test_01.jpg", "dry", None),
        ("test", "cctv_flooded_test_02.jpg", "flood_heavy", [(0.15, 0.55), (0.85, 0.55), (0.9, 0.9), (0.1, 0.9)])
    ]
    
    for split, fname, stype, poly in samples:
        img_path = DATASET_DIR / "images" / split / fname
        lbl_path = DATASET_DIR / "labels" / split / f"{Path(fname).stem}.txt"
        
        # Create road background (asphalt texture)
        img = np.full((h, w, 3), 70, dtype=np.uint8)
        # Add road perspective trapezoid
        road_pts = np.array([[180, 200], [460, 200], [600, 480], [40, 480]], np.int32)
        cv2.fillPoly(img, [road_pts], (45, 45, 45))
        
        # Add lane markings
        cv2.line(img, (320, 200), (320, 480), (220, 220, 220), 3)
        
        if stype == "dry":
            # Normal dry asphalt with slight noise
            noise = np.random.normal(0, 5, img.shape).astype(np.int8)
            img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)
            lbl_path.write_text("", encoding="utf-8")
            
        elif stype == "wet_reflection":
            # Darker wet asphalt + bright vertical light smear reflections
            img[200:480, 50:590] = (img[200:480, 50:590] * 0.7).astype(np.uint8)
            # Add streetlight reflection vertical beam
            cv2.ellipse(img, (300, 360), (30, 90), 0, 0, 360, (140, 150, 160), -1)
            lbl_path.write_text("", encoding="utf-8")
            
        elif stype == "puddle":
            # Very small localized puddle
            cv2.ellipse(img, (350, 380), (25, 12), 0, 0, 360, (60, 70, 75), -1)
            lbl_path.write_text("", encoding="utf-8")
            
        elif "flood" in stype:
            # Water accumulation overlay
            overlay = img.copy()
            abs_pts = [(int(x * w), int(y * h)) for (x, y) in poly]
            cv2.fillPoly(overlay, [np.array(abs_pts, np.int32)], (90, 85, 75))
            # Blend water layer with ripples/muddy tint
            cv2.addWeighted(overlay, 0.75, img, 0.25, 0, img)
            
            # Format YOLO segmentation label: 0 x1 y1 x2 y2 ...
            tokens = ["0"] + [f"{x:.4f} {y:.4f}" for (x, y) in poly]
            lbl_path.write_text(" ".join(tokens) + "\n", encoding="utf-8")
            
        cv2.imwrite(str(img_path), img)
        print(f"Generated sample: {img_path.name} ({split})")

if __name__ == "__main__":
    create_synthetic_road_scenes()
