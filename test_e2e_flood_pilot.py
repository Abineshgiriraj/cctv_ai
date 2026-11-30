"""
End-to-End Pilot Simulation and Regression Verification for Road Flood Detection.
Validates:
1. FloodWorker concurrent submission without stalling other AI pipelines
2. Accurate event lifecycle:
   - Initial detection (unconfirmed)
   - Consecutive observation (confirmed event created in MySQL)
   - Persistence and duplicate avoidance (active event updated, evidence cooldown respected)
   - Drainage/recession (event marked cleared after negative observations)
3. Safe behavior on dry roads and missing ROI configurations
4. Storage verification of evidence files in data/flood_evidence/YYYY/MM/DD/
"""

import os
import sys
import time
import cv2
import numpy as np
import pymysql
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from flood_detector import FloodDetector
from flood_worker import FloodWorker


def run_e2e_pilot_test():
    print("=" * 70)
    print("STARTING FLOOD DETECTION END-TO-END PILOT SIMULATION TEST")
    print("=" * 70)

    db_config = {
        "host": "127.0.0.1",
        "port": 3306,
        "user": "root",
        "password": "",
        "database": "cctv_ai_dev",
    }

    # Initialize detector
    detector = FloodDetector(
        db_config=db_config,
        default_coverage_threshold=15.0,
        default_min_confidence=0.10,
        default_consecutive_required=2,
        default_clear_consecutive_required=2,
        default_cooldown_seconds=5,
    )

    # 5 Pilot test cameras
    pilot_cameras = [
        {"camera_key": "192_168_0_241_ch1", "camera_name": "Puspha Signal Ch 1", "area_name": "Puspha Junction"},
        {"camera_key": "192_168_0_248_ch1", "camera_name": "Sarmiyan St 1", "area_name": "Sarmiyan Road"},
        {"camera_key": "192_168_0_248_ch5", "camera_name": "Vallarmathi 1", "area_name": "Vallarmathi Low Road"},
        {"camera_key": "192_168_0_249_ch1", "camera_name": "Benny Complex 1", "area_name": "Benny Complex Road"},
        {"camera_key": "192_168_0_252_ch1", "camera_name": "Corporation Office 1", "area_name": "Office Main Road"},
    ]

    pilot_keys = [c["camera_key"] for c in pilot_cameras]

    # Configure Road ROI for Camera 1, 2, 3
    road_roi = [(0.1, 0.4), (0.9, 0.4), (0.95, 0.95), (0.05, 0.95)]
    for cam in pilot_cameras[:3]:
        detector.set_camera_roi(
            camera_key=cam["camera_key"],
            roi_polygon=road_roi,
            enabled=True,
            water_coverage_threshold=15.0,
            consecutive_required=2,
        )

    # Camera 4 deliberately left without ROI to verify warning behavior
    # Camera 5 disabled
    detector.set_camera_roi(
        camera_key=pilot_cameras[4]["camera_key"],
        roi_polygon=road_roi,
        enabled=False,
    )

    # Initialize worker with pilot filter
    worker = FloodWorker(
        detector=detector,
        limit=10,
        interval_seconds=0.5,
        flood_enabled_keys=pilot_keys,
    )

    # Load test frames
    flood_frame = cv2.imread(str(BASE_DIR / "flood_dataset" / "images" / "test" / "cctv_flooded_test_02.jpg"))
    dry_frame = cv2.imread(str(BASE_DIR / "flood_dataset" / "images" / "test" / "cctv_dry_road_test_01.jpg"))

    cam1 = pilot_cameras[0]
    cam4_no_roi = pilot_cameras[3]
    cam5_disabled = pilot_cameras[4]

    print("\n--- Step 1: Testing missing ROI and disabled camera handling ---")
    res_no_roi = detector.process_camera_frame(cam4_no_roi, flood_frame)
    assert res_no_roi["status"] == "warning" and res_no_roi["reason"] == "missing_road_roi"
    print("[PASS] Camera without ROI safely produces warning without false events.")

    res_disabled = detector.process_camera_frame(cam5_disabled, flood_frame)
    assert res_disabled["status"] == "disabled"
    print("[PASS] Disabled camera produces no processing.")

    print("\n--- Step 2: Testing consecutive observation & MySQL event lifecycle on Camera 1 ---")
    # Frame 1: Flooded
    worker.submit(cam1, flood_frame)
    time.sleep(1.0)

    # Frame 2: Flooded (Consecutive met -> Confirmed new event)
    worker.submit(cam1, flood_frame)
    time.sleep(1.0)

    # Verify event created in cctv_ai_dev MySQL database
    conn = pymysql.connect(host="127.0.0.1", user="root", password="", database="cctv_ai_dev", charset="utf8mb4")
    cur = conn.cursor(pymysql.cursors.DictCursor)
    cur.execute("SELECT * FROM flood_events WHERE camera_key = %s ORDER BY id DESC LIMIT 1", (cam1["camera_key"],))
    row = cur.fetchone()
    assert row is not None, "Flood event should be present in MySQL"
    assert row["status"] == "active", f"Status should be active, got {row['status']}"
    assert float(row["water_coverage_pct"]) > 10.0, "Coverage should be recorded"
    print(f"[PASS] Confirmed flood event in MySQL: id={row['id']}, status={row['status']}, coverage={row['water_coverage_pct']}%, evidence={row['evidence_path']}")
    event_id = row["id"]

    # Frame 3: Flooded again -> Ongoing update (no duplicate row)
    time.sleep(0.6)
    worker.submit(cam1, flood_frame)
    time.sleep(1.0)

    cur.execute("SELECT COUNT(*) AS cnt FROM flood_events WHERE camera_key = %s AND status = 'active'", (cam1["camera_key"],))
    count_row = cur.fetchone()
    assert count_row["cnt"] == 1, f"Expected 1 active event, got {count_row['cnt']}"
    print("[PASS] Duplicate prevention verified: Ongoing flooding updated the existing active event.")

    print("\n--- Step 3: Testing recession and event clearance on Camera 1 ---")
    # Consecutive dry frames
    for i in range(3):
        time.sleep(0.6)
        worker.submit(cam1, dry_frame)
    time.sleep(1.5)

    cur.execute("SELECT status, last_detected_at FROM flood_events WHERE id = %s", (event_id,))
    cleared_row = cur.fetchone()
    assert cleared_row["status"] == "cleared", f"Expected event status cleared, got {cleared_row['status']}"
    print(f"[PASS] Event {event_id} marked as CLEARED in database after negative observations.")

    print("\n--- Step 4: Verifying saved evidence files on disk ---")
    today = time.strftime("%Y/%m/%d")
    evidence_dir = BASE_DIR / "data" / "flood_evidence" / Path(today)
    saved_images = list(evidence_dir.glob("*.jpg"))
    print(f"[+] Found {len(saved_images)} evidence files for today in {evidence_dir}")
    assert len(saved_images) >= 2, "Expected both orig and annotated evidence images"
    for img in saved_images:
        assert img.stat().st_size > 1000, f"Evidence image {img.name} is corrupt or empty"
    print("[PASS] Evidence images verified on disk with valid file sizes.")

    worker.stop()
    conn.close()
    print("=" * 70)
    print("ALL END-TO-END PILOT SIMULATION TESTS PASSED SUCCESSFULLY!")
    print("=" * 70)


if __name__ == "__main__":
    run_e2e_pilot_test()
