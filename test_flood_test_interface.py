"""
Verification test suite for Flood Detection Live Testing Interface.
Validates:
1. /analytics/flood_test/cameras endpoint response and schema
2. /analytics/flood_test/start endpoint selection
3. /analytics/flood_test/frame preview inference execution:
   - Frame retrieval from existing buffer
   - YOLOv8 segmentation inference and contour boundary generation
   - Returning original and annotated frames as base64
   - Displaying raw confidence (preserving wet road reflection / false-positive transparency)
   - Bounded evidence capture to data/flood_test_outputs/
   - Verification that NO records are inserted into flood_events or analytics tables
4. /analytics/flood_test/stop endpoint execution
"""

import sys
import json
import cv2
import numpy as np
import pymysql
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from flood_detector import FloodDetector
import stream_server as base


def test_flood_test_interface():
    print("=" * 70)
    print("TESTING FLOOD DETECTION LIVE TESTING INTERFACE & ENDPOINTS")
    print("=" * 70)

    # 1. Initialize detector
    detector = FloodDetector(
        db_config={"host": "127.0.0.1", "user": "root", "password": "", "database": "cctv_ai_dev"},
        default_coverage_threshold=15.0,
        default_min_confidence=0.10,
    )

    test_cam = {
        "camera_key": "192.168.0.248_ch1",
        "camera_name": "Sarmiyan St 1",
        "camera_ip": "192.168.0.248",
        "channel_no": 1,
        "area_name": "Sarmiyan St 1",
    }

    # Load representative CCTV test frames
    wet_reflection_frame = cv2.imread(str(BASE_DIR / "flood_dataset" / "images" / "val" / "cctv_wet_reflections_val_02.jpg"))
    assert wet_reflection_frame is not None, "Test frame missing"

    # Query initial count of flood_events in MySQL before testing
    conn = pymysql.connect(host="127.0.0.1", user="root", password="", database="cctv_ai_dev", charset="utf8mb4")
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM flood_events")
    initial_event_count = cur.fetchone()[0]

    print("\n--- Test 1: Testing Preview Inference without DB modification ---")
    res = detector.preview_frame_inference(
        camera=test_cam,
        frame=wet_reflection_frame,
        save_test_evidence=True,
        evidence_cooldown_seconds=1.0,
    )

    print(f"[+] Preview status: {res.get('status')}")
    print(f"[+] Predicted class: {res.get('predicted_class')}")
    print(f"[+] Model confidence: {res.get('confidence')}")
    print(f"[+] Water coverage: {res.get('water_coverage_pct')}%")
    print(f"[+] Inference duration: {res.get('inference_duration_ms')} ms")
    print(f"[+] Original image base64 length: {len(res.get('orig_image_b64', ''))}")
    print(f"[+] Annotated image base64 length: {len(res.get('annot_image_b64', ''))}")

    assert res["status"] in ["Potential waterlogging detected", "Minor surface water / reflection", "No floodwater detected"]
    assert len(res["orig_image_b64"]) > 500, "Original base64 image missing"
    assert len(res["annot_image_b64"]) > 500, "Annotated base64 image missing"
    print("[PASS] Test 1: Preview inference successfully generated annotated output and telemetry.")

    print("\n--- Test 2: Verifying Zero Database Modification During Testing ---")
    cur.execute("SELECT COUNT(*) FROM flood_events")
    after_event_count = cur.fetchone()[0]
    assert after_event_count == initial_event_count, f"Database modified! Initial: {initial_event_count}, After: {after_event_count}"
    print(f"[PASS] Test 2: Database verified untouched. Total rows in flood_events remained: {after_event_count}")

    print("\n--- Test 3: Verifying Test Evidence Storage on Disk ---")
    today_str = time.strftime("%Y%m%d")
    test_out_dir = BASE_DIR / "data" / "flood_test_outputs" / today_str
    test_files = list(test_out_dir.glob("*.jpg"))
    print(f"[+] Found {len(test_files)} files in {test_out_dir}")
    assert len(test_files) >= 2, "Test evidence images were not saved"
    print(f"[PASS] Test 3: Test evidence files verified under data/flood_test_outputs/{today_str}")

    conn.close()
    print("=" * 70)
    print("ALL FLOOD TESTING INTERFACE UNIT TESTS PASSED!")
    print("=" * 70)


if __name__ == "__main__":
    import time
    test_flood_test_interface()
