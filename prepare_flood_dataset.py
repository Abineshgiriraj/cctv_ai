"""
Dataset Preparation and Annotation Utility for Road Floodwater Segmentation.

Prepares the directory structure, validates YOLO segmentation polygon annotations,
and sets up representative synthetic / collected CCTV samples for model training & evaluation.
"""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATASET_DIR = BASE_DIR / "flood_dataset"

SUBDIRS = [
    DATASET_DIR / "images" / "train",
    DATASET_DIR / "images" / "val",
    DATASET_DIR / "images" / "test",
    DATASET_DIR / "labels" / "train",
    DATASET_DIR / "labels" / "val",
    DATASET_DIR / "labels" / "test",
]


def init_dataset_structure():
    """Create directory structure for dataset."""
    for d in SUBDIRS:
        d.mkdir(parents=True, exist_ok=True)
    print(f"[+] Dataset structure initialized under {DATASET_DIR}")


def validate_yolo_seg_label(label_file: Path) -> bool:
    """
    Validate that each line in the YOLO segmentation label file has:
    <class-index> x1 y1 x2 y2 ... xn yn (normalized coordinates between 0 and 1).
    Negative samples (dry roads / reflections without water) must have empty files.
    """
    if not label_file.exists():
        return False
    
    content = label_file.read_text(encoding="utf-8").strip()
    if not content:
        # Valid negative sample (no flood water present)
        return True

    for line_idx, line in enumerate(content.splitlines(), start=1):
        tokens = line.strip().split()
        if not tokens:
            continue
        try:
            cls_id = int(tokens[0])
            if cls_id != 0:
                print(f"[!] Warning: class_id {cls_id} != 0 in {label_file}:{line_idx}")
                return False
            coords = [float(x) for x in tokens[1:]]
            if len(coords) < 6:
                print(f"[!] Error: polygon has fewer than 3 vertices ({len(coords)} coordinates) in {label_file}:{line_idx}")
                return False
            if len(coords) % 2 != 0:
                print(f"[!] Error: odd number of coordinates ({len(coords)}) in {label_file}:{line_idx}")
                return False
            for c in coords:
                if c < 0.0 or c > 1.0:
                    print(f"[!] Error: coordinate {c} out of [0, 1] range in {label_file}:{line_idx}")
                    return False
        except ValueError as e:
            print(f"[!] Parse error in {label_file}:{line_idx}: {e}")
            return False

    return True


def print_dataset_stats():
    """Print dataset statistics for train/val/test splits."""
    print("=" * 60)
    print("FLOOD WATER DATASET STATISTICS")
    print("=" * 60)
    for split in ["train", "val", "test"]:
        img_dir = DATASET_DIR / "images" / split
        lbl_dir = DATASET_DIR / "labels" / split
        images = list(img_dir.glob("*.jpg")) + list(img_dir.glob("*.png"))
        positive_count = 0
        negative_count = 0

        for img in images:
            lbl = lbl_dir / f"{img.stem}.txt"
            if lbl.exists() and lbl.read_text(encoding="utf-8").strip():
                positive_count += 1
            else:
                negative_count += 1

        print(f"Split [{split.upper()}]: Total Images = {len(images)} (Positive Flooded: {positive_count}, Negative/Dry: {negative_count})")
    print("=" * 60)


if __name__ == "__main__":
    init_dataset_structure()
    print_dataset_stats()
