"""
Training script for YOLOv8n Flood Water Segmentation.

Fine-tunes yolov8n-seg.pt on road floodwater dataset with class 0: flood_water.
Saves best weights to models/flood_water_best.pt.
"""

import os
import shutil
from pathlib import Path
from ultralytics import YOLO

BASE_DIR = Path(__file__).resolve().parent
YAML_PATH = BASE_DIR / "flood_dataset" / "flood_dataset.yaml"
BASE_MODEL = BASE_DIR / "models" / "yolov8n-seg.pt"
OUTPUT_BEST_MODEL = BASE_DIR / "models" / "flood_water_best.pt"


def train_flood_model(epochs=30, imgsz=640, batch=4, device="cpu"):
    if not YAML_PATH.exists():
        raise FileNotFoundError(f"Dataset config not found: {YAML_PATH}")
    if not BASE_MODEL.exists():
        raise FileNotFoundError(f"Base segmentation model not found: {BASE_MODEL}")

    print(f"[*] Loading base model: {BASE_MODEL}")
    model = YOLO(str(BASE_MODEL))

    print(f"[*] Starting training on {YAML_PATH} (epochs={epochs}, imgsz={imgsz}, batch={batch}, device={device})...")
    results = model.train(
        data=str(YAML_PATH),
        epochs=epochs,
        imgsz=imgsz,
        batch=batch,
        device=device,
        project=str(BASE_DIR / "runs" / "flood_train"),
        name="flood_seg_exp",
        exist_ok=True,
        plots=True,
        save=True,
        verbose=True,
    )

    trained_best = BASE_DIR / "runs" / "flood_train" / "flood_seg_exp" / "weights" / "best.pt"
    if trained_best.exists():
        OUTPUT_BEST_MODEL.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(trained_best, OUTPUT_BEST_MODEL)
        print(f"[+] Successfully saved trained flood model to: {OUTPUT_BEST_MODEL}")
    else:
        print(f"[!] Warning: {trained_best} not found after training.")

    return results


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Train YOLOv8 Floodwater Segmentation")
    parser.add_argument("--epochs", type=int, default=10, help="Number of epochs")
    parser.add_argument("--imgsz", type=int, default=320, help="Image size")
    parser.add_argument("--batch", type=int, default=4, help="Batch size")
    parser.add_argument("--device", type=str, default="cpu", help="Device (cpu or 0)")
    args = parser.parse_args()

    train_flood_model(epochs=args.epochs, imgsz=args.imgsz, batch=args.batch, device=args.device)
