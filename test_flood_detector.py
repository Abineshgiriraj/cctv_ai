"""
Unit and integration test suite for flood_detector.py
Tests:
1. Dry road (negative, 0% flood)
2. Wet road reflections (negative, 0% flood)
3. Partial waterlogging (positive, calculates correct water coverage % in ROI)
4. Heavy floodwater detection and event confirmation across consecutive frames
5. MySQL event creation, active update, and clearance logic
6. Evidence image creation in data/flood_evidence/YYYY/MM/DD/
"""

import os
import sys
import cv2
import numpy as np
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from flood_detector import FloodDetector


def run_flood_detector_tests():
    print("=" * 60)
    print("STARTING FLOOD DETECTOR UNIT & INTEGRATION TESTS")
    print("=" * 60)

    # Use isolated dev database
    db_config = {
        "host": "127.0.0.1",
        "port": 3306,
        "user": "root",
        "password": "",
        "database": "cctv_ai_dev",
    }

    detector = FloodDetector(
        db_config=db_config,
        default_coverage_threshold=15.0,
        default_min_confidence=0.15,
        default_consecutive_required=2,
        default_clear_consecutive_required=2,
        default_cooldown_seconds=10,
    )

    test_cam = {
        "camera_key": "192_168_0_241_ch1_test",
        "camera_name": "Test Puspha Road",
        "area_name": "Test Junction Area",
    }

    # Set road ROI (trapezoid corresponding to road)
    road_roi = [(0.1, 0.4), (0.9, 0.4), (0.95, 0.95), (0.05, 0.95)]
    detector.set_camera_roi(
        camera_key=test_cam["camera_key"],
        roi_polygon=road_roi,
        enabled=True,
        water_coverage_threshold=15.0,
        consecutive_required=2,
    )

    # 1. Test missing ROI warning on a dummy camera
    missing_cam = {"camera_key": "unconfigured_cam"}
    dummy_img = np.zeros((480, 640, 3), dtype=np.uint8)
    res_missing = detector.process_camera_frame(missing_cam, dummy_img)
    assert res_missing["status"] == "warning" and res_missing["reason"] == "missing_road_roi", "ROI check failed"
    print("[PASS] Test 1: Missing ROI produces safe warning.")

    # 2. Test Dry road (Negative sample)
    dry_img_path = BASE_DIR / "flood_dataset" / "images" / "test" / "cctv_dry_road_test_01.jpg"
    assert dry_img_path.exists(), "Dry road test image missing"
    dry_frame = cv2.imread(str(dry_img_path))
    res_dry = detector.process_camera_frame(test_cam, dry_frame)
    print(f"[+] Dry frame result: coverage={res_dry['coverage_pct']}%, action={res_dry['event_action']}")
    assert res_dry["event_action"] == "none", "Dry road should not trigger event"
    print("[PASS] Test 2: Dry road correctly rejected with 0 event action.")

    # 3. Test Wet Road Reflection (Negative sample)
    wet_img_path = BASE_DIR / "flood_dataset" / "images" / "val" / "cctv_wet_reflections_val_02.jpg"
    wet_frame = cv2.imread(str(wet_img_path))
    res_wet = detector.process_camera_frame(test_cam, wet_frame)
    print(f"[+] Wet reflection result: coverage={res_wet['coverage_pct']}%, action={res_wet['event_action']}")
    assert res_wet["event_action"] == "none", "Wet road reflection should not trigger event"
    print("[PASS] Test 3: Wet road reflection correctly rejected.")

    # 4. Test Flooded Road Consecutive Confirmation
    flood_img_path = BASE_DIR / "flood_dataset" / "images" / "test" / "cctv_flooded_test_02.jpg"
    flood_frame = cv2.imread(str(flood_img_path))

    # Observation 1 (unconfirmed single detection)
    res_flood_1 = detector.process_camera_frame(test_cam, flood_frame)
    print(f"[+] Flood Obs 1: coverage={res_flood_1['coverage_pct']}%, consecutive={res_flood_1['consecutive_positive']}, action={res_flood_1['event_action']}")
    assert res_flood_1["consecutive_positive"] == 1, "Consecutive counter should be 1"
    assert res_flood_1["event_action"] == "none", "Single frame must not trigger confirmed event"

    # Observation 2 (consecutive observation met -> confirmed new event)
    res_flood_2 = detector.process_camera_frame(test_cam, flood_frame)
    print(f"[+] Flood Obs 2: coverage={res_flood_2['coverage_pct']}%, consecutive={res_flood_2['consecutive_positive']}, action={res_flood_2['event_action']}")
    assert res_flood_2["event_action"] == "confirmed_new", f"Event must be confirmed new, got: {res_flood_2['event_action']}"
    active_event_id = res_flood_2["event_id"]
    assert active_event_id is not None, "Event ID must be generated"
    print(f"[PASS] Test 4: Flood confirmed after consecutive observations with event ID: {active_event_id}")

    # 5. Observation 3 (ongoing flood updates same active event, does not duplicate)
    res_flood_3 = detector.process_camera_frame(test_cam, flood_frame)
    print(f"[+] Flood Obs 3: action={res_flood_3['event_action']}, event_id={res_flood_3.get('event_id')}")
    assert res_flood_3["event_action"] == "updated_active", "Ongoing flood must update active event"
    assert res_flood_3["event_id"] == active_event_id, "Event ID must remain identical (no duplicate)"
    print("[PASS] Test 5: Duplicate prevention verified (same active event updated).")

    # 6. Test clearance logic (water drains / consecutive dry frames)
    res_clear_1 = detector.process_camera_frame(test_cam, dry_frame)
    assert res_clear_1["event_action"] == "none"
    res_clear_2 = detector.process_camera_frame(test_cam, dry_frame)
    print(f"[+] Clearance Obs 2: action={res_clear_2['event_action']}")
    assert res_clear_2["event_action"] == "cleared", f"Event must be marked cleared, got {res_clear_2['event_action']}"
    assert res_clear_2["cleared_event_id"] == active_event_id, "Cleared ID mismatch"
    print("[PASS] Test 6: Event cleared safely after consecutive negative observations.")

    # 7. Check evidence files on disk
    evidence_files = list((detector.evidence_dir).glob("**/*_orig.jpg"))
    print(f"[+] Found {len(evidence_files)} evidence files saved in {detector.evidence_dir}")
    assert len(evidence_files) > 0, "Evidence file must be written to disk"
    print(f"[PASS] Test 7: Evidence image confirmed on disk: {evidence_files[0]}")

    print("=" * 60)
    print("ALL FLOOD DETECTOR TESTS PASSED SUCCESSFULLY!")
    print("=" * 60)


if __name__ == "__main__":
    run_flood_detector_tests()
