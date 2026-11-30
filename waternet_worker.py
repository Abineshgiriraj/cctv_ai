"""
WaterNetWorker Module for CivicVision Nexus.

All-Camera Automated Monitoring and Inference Scheduler for Road Flooding Detection.
Features:
- Dynamic discovery of ALL configured cameras from Config.CAMERAS (not hardcoded count)
- Pulls frames non-intrusively from existing OpenCV frame buffers (stream_server.latest_cv_frames)
- Does NOT open any new RTSP connections or duplicate video capture pipelines
- Bounded round-robin inference scheduling designed for CPU latency (0.9s - 1.2s per inference)
- Skips offline or empty cameras gracefully
- Bounded inference queue: drops stale frames and processes only latest frames
- Temporal confirmation: consecutive positive observations required before logging confirmed flood
- Automatic photographic evidence capture: saves original CCTV frame and WaterNet segmentation image to data/flood_evidence/YYYY/MM/DD/
- Automatic MySQL persistence: logs confirmed active flood events and updates cleared status in cctv_ai_dev
- Cooldown management preventing redundant disk writes for ongoing active events
- Real-time telemetry: tracking configured, online, monitored, queue, and cycle-time metrics
"""

import os
import time
import math
import json
import logging
import threading
from datetime import datetime
from pathlib import Path
from collections import OrderedDict, defaultdict
from typing import Dict, List, Optional, Tuple, Any, Callable

import cv2
import numpy as np
import pymysql
from waternet_quality import filter_water, screening_decision, visibility_metrics, render_water_outline

log = logging.getLogger("waternet_worker")


class WaterNetWorker:
    """
    Decoupled background worker for round-robin WaterNet inference across all configured CCTV cameras.
    """

    _instance = None
    _singleton_lock = threading.Lock()

    @classmethod
    def get_instance(cls, **kwargs):
        with cls._singleton_lock:
            if cls._instance is None:
                cls._instance = cls(**kwargs)
            return cls._instance

    def __init__(
        self,
        detector,
        cameras_getter: Callable[[], List[Dict[str, Any]]],
        frames_getter: Callable[[], Dict[str, np.ndarray]],
        status_getter: Callable[[], Dict[str, Dict[str, Any]]],
        db_config: Optional[Dict[str, Any]] = None,
        base_dir: Optional[str] = None,
        consecutive_required: int = 3,
        clear_consecutive_required: int = 5,
        default_coverage_threshold: float = 15.0,
        default_min_confidence: float = 0.40,
        cooldown_seconds: int = 300,
        bounded_limit: int = 50,
        cycle_delay_seconds: float = 0.1,
        snapshot_getter=None,
        auto_start=True,
    ):
        self.detector = detector
        self.get_cameras = cameras_getter
        self.get_frames = frames_getter
        self.get_camera_status = status_getter
        self.get_snapshot = snapshot_getter
        self.max_frame_age = 10.0
        self.base_dir = Path(base_dir) if base_dir else Path(__file__).resolve().parent

        self.db_config = db_config or {
            "host": os.getenv("DB_HOST", "127.0.0.1"),
            "port": int(os.getenv("DB_PORT", 3306)),
            "user": os.getenv("DB_USER", "root"),
            "password": os.getenv("DB_PASSWORD", ""),
            "database": os.getenv("DB_NAME", "cctv_ai_dev"),
        }

        self.consecutive_required = consecutive_required
        self.clear_consecutive_required = clear_consecutive_required
        self.default_coverage_threshold = default_coverage_threshold
        self.default_min_confidence = default_min_confidence
        self.cooldown_seconds = cooldown_seconds
        self.bounded_limit = bounded_limit
        self.cycle_delay_seconds = cycle_delay_seconds

        # Evidence folder structure: data/flood_evidence/YYYY/MM/DD/
        self.evidence_base = self.base_dir / "data" / "flood_evidence"
        self.evidence_base.mkdir(parents=True, exist_ok=True)

        self.lock = threading.Lock()
        self._running = False
        self._worker_thread: Optional[threading.Thread] = None

        # Per-camera state tracking
        # camera_key -> {
        #   "consecutive_positive": int,
        #   "consecutive_negative": int,
        #   "active_event_id": Optional[int],
        #   "last_coverage": float,
        #   "last_prob": float,
        #   "last_evidence_saved": float,
        #   "last_processed_at": float,
        # }
        self.camera_states = defaultdict(lambda: {
            "consecutive_positive": 0,
            "consecutive_negative": 0,
            "active_event_id": None,
            "last_coverage": 0.0,
            "last_prob": 0.0,
            "last_evidence_saved": 0.0,
            "last_processed_at": 0.0,
            "last_frame_at": 0.0,
            "observation_status": "waiting",
            "last_attempt_at": 0.0,
            "last_inference_at": 0.0,
            "has_roi": False,
            "quality": None,
        })

        # Telemetry metrics
        self.telemetry = {
            "total_configured": 0,
            "online_cameras": 0,
            "monitored_cameras": 0,
            "currently_processing_key": None,
            "last_inference_ms": 0.0,
            "avg_inference_ms": 0.0,
            "total_inferences": 0,
            "total_flood_events": 0,
            "active_flood_events": 0,
            "last_cycle_duration_seconds": 0.0,
            "estimated_full_cycle_seconds": 0.0,
            "last_run_timestamp": None,
            "enabled": False,
        }
        self._inference_durations = []

        # Start automatically if enabled
        if auto_start and self.detector.model_loaded:
            self.start()

    def _get_db_connection(self):
        return pymysql.connect(
            host=self.db_config.get("host", "127.0.0.1"),
            port=int(self.db_config.get("port", 3306)),
            user=self.db_config.get("user", "root"),
            password=self.db_config.get("password", ""),
            database=self.db_config.get("database", "cctv_ai_dev"),
            charset="utf8mb4",
            autocommit=False,
            connect_timeout=3,
            cursorclass=pymysql.cursors.DictCursor,
        )

    def start(self):
        with self.lock:
            if self._running or not self.detector.model_loaded:
                return
            self._running = True
            self.telemetry["enabled"] = True
            self._worker_thread = threading.Thread(
                target=self._scheduler_loop,
                name="WaterNet-AllCamera-Worker",
                daemon=True,
            )
            self._worker_thread.start()
            log.info("WaterNet All-Camera Monitoring Worker started.")

    def stop(self):
        with self.lock:
            self._running = False
            self.telemetry["enabled"] = False
            log.info("WaterNet All-Camera Monitoring Worker stopping...")

    def _save_evidence(
        self,
        camera_key: str,
        frame: np.ndarray,
        annotated: np.ndarray,
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Saves original and annotated images in structured folders data/flood_evidence/YYYY/MM/DD/.
        Returns relative paths (forward slashes) for frontend/database.
        """
        now = datetime.now()
        date_dir = self.evidence_base / now.strftime("%Y") / now.strftime("%m") / now.strftime("%d")
        date_dir.mkdir(parents=True, exist_ok=True)

        time_str = now.strftime("%H%M%S_%f")
        safe_key = camera_key.replace(".", "_").replace("/", "_").replace(":", "_")
        orig_filename = f"{safe_key}_{time_str}_orig.jpg"
        annot_filename = f"{safe_key}_{time_str}_annot.jpg"

        orig_path = date_dir / orig_filename
        annot_path = date_dir / annot_filename

        try:
            if not cv2.imwrite(str(orig_path), frame) or not cv2.imwrite(str(annot_path), annotated):
                raise IOError("Could not save both evidence images")

            # Standardized relative path with forward slashes
            rel_orig = f"data/flood_evidence/{now.strftime('%Y/%m/%d')}/{orig_filename}"
            rel_annot = f"data/flood_evidence/{now.strftime('%Y/%m/%d')}/{annot_filename}"
            return rel_orig, rel_annot
        except Exception as exc:
            log.exception("Failed to write flood evidence images for %s: %s", camera_key, exc)
            return None, None

    def _sync_flood_event_db(
        self,
        camera: Dict[str, Any],
        coverage_pct: float,
        confidence: float,
        severity: str,
        inference_ms: float,
        evidence_path: Optional[str] = None,
        annotated_path: Optional[str] = None,
        is_cleared: bool = False,
    ) -> Optional[int]:
        """
        Database synchronization with transactions on cctv_ai_dev.
        Creates new flood event or updates existing active event.
        """
        camera_key = camera["camera_key"]
        camera_name = camera.get("camera_name") or camera.get("name") or camera_key
        area = camera.get("area_name") or camera.get("area") or "Monitored Junction"
        state = self.camera_states[camera_key]
        active_id = state["active_event_id"]
        now = datetime.now()

        try:
            with self._get_db_connection() as conn:
                with conn.cursor() as cur:
                    if is_cleared and active_id:
                        cur.execute("""
                            UPDATE flood_events
                            SET status = 'cleared',
                                cleared_at = %s,
                                last_detected_at = %s,
                                updated_at = CURRENT_TIMESTAMP
                            WHERE id = %s
                        """, (now, now, active_id))
                        conn.commit()
                        log.info("Cleared active flood event id=%s for camera=%s", active_id, camera_key)
                        state["active_event_id"] = None
                        return None

                    if not active_id:
                        # Insert brand new confirmed event
                        cur.execute("""
                            INSERT INTO flood_events (
                                session_id, camera_key, camera_name, area,
                                first_detected_at, last_detected_at,
                                water_coverage_pct, confidence, severity, status,
                                evidence_path, annotated_image_path, model_version,
                                consecutive_observations, inference_duration_ms, metadata_json
                            ) VALUES (
                                %s, %s, %s, %s,
                                %s, %s,
                                %s, %s, %s, 'active',
                                %s, %s, 'WaterNet-LinkNet-B4',
                                %s, %s, %s
                            )
                        """, (
                            "waternet_auto",
                            camera_key,
                            camera_name,
                            area,
                            now,
                            now,
                            coverage_pct,
                            confidence,
                            severity,
                            evidence_path,
                            annotated_path,
                            state["consecutive_positive"],
                            inference_ms,
                            json.dumps({
                                "model": "V-FloodNet WaterNet",
                                "backbone": "EfficientNet-B4",
                                "auto_confirmed": False,
                                "detection_scope": "road_roi" if state.get("has_roi") else "full_frame",
                                "verification": "operator_review_required",
                                "pipeline": "waternet_v3",
                            }),
                        ))
                        new_id = cur.lastrowid
                        conn.commit()
                        state["active_event_id"] = new_id
                        log.info("New confirmed flood event id=%s logged in MySQL for camera=%s (coverage=%.1f%%)",
                                 new_id, camera_key, coverage_pct)
                        return new_id
                    else:
                        # Update ongoing active event
                        update_sql = """
                            UPDATE flood_events
                            SET last_detected_at = %s,
                                water_coverage_pct = %s,
                                confidence = %s,
                                severity = %s,
                                consecutive_observations = consecutive_observations + 1,
                                inference_duration_ms = %s
                        """
                        params = [now, coverage_pct, confidence, severity, inference_ms]
                        if evidence_path and annotated_path:
                            update_sql += ", evidence_path = %s, annotated_image_path = %s"
                            params.extend([evidence_path, annotated_path])
                        update_sql += " WHERE id = %s AND status = 'active'"
                        params.append(active_id)

                        cur.execute(update_sql, tuple(params))
                        conn.commit()
                        log.info("Updated ongoing flood event id=%s for camera=%s (coverage=%.1f%%)",
                                 active_id, camera_key, coverage_pct)
                        return active_id
        except Exception as exc:
            log.exception("Database error syncing flood event for %s: %s", camera_key, exc)
            return active_id

    def _determine_severity(self, coverage_pct: float) -> str:
        if coverage_pct >= 40.0:
            return "critical"
        elif coverage_pct >= 25.0:
            return "high"
        elif coverage_pct >= 15.0:
            return "medium"
        return "low"

    def _scheduler_loop(self):
        """Continuously revisit the least recently attempted eligible camera."""
        log.info("Entering continuous all-camera WaterNet scheduler.")
        while self._running:
            try:
                cameras = list(self.get_cameras())
                statuses = self.get_camera_status()
                eligible = []
                online = 0
                for cam in cameras:
                    key = cam["camera_key"]
                    connected = bool(statuses.get(key, {}).get("connected"))
                    online += int(connected)
                    state = self.camera_states[key]
                    enabled = self.detector.get_camera_config(key).get("enabled", True)
                    if not enabled or not connected:
                        state["observation_status"] = "disabled" if not enabled else "offline"
                        state["consecutive_positive"] = 0
                        state["consecutive_negative"] = 0
                    else:
                        eligible.append(cam)
                self.telemetry["total_configured"] = len(cameras)
                self.telemetry["online_cameras"] = online
                self.telemetry["monitored_cameras"] = len(eligible)
                if not eligible:
                    self.telemetry["currently_processing_key"] = None
                    time.sleep(1.0)
                    continue
                cam = min(eligible, key=lambda c: self.camera_states[c["camera_key"]]["last_attempt_at"])
                key = cam["camera_key"]
                state = self.camera_states[key]
                now = time.time()
                if now - state["last_attempt_at"] < 1.0:
                    time.sleep(0.25)
                    continue
                state["last_attempt_at"] = now
                self.telemetry["currently_processing_key"] = key
                try:
                    if self.get_snapshot:
                        frame, st = self.get_snapshot(key)
                    else:
                        frame = self.get_frames().get(key)
                        st = self.get_camera_status().get(key, {})
                    captured = st.get("last_frame_at")
                    if (not st.get("connected") or frame is None or not frame.size
                            or not isinstance(captured, (int, float))
                            or not 0 <= time.time() - captured <= self.max_frame_age):
                        state["observation_status"] = "waiting_for_fresh_frame"
                        state["consecutive_positive"] = 0
                        state["consecutive_negative"] = 0
                    elif captured > state["last_frame_at"]:
                        state["last_frame_at"] = captured
                        self._process_camera_job(cam, frame)
                except Exception:
                    state["observation_status"] = "processing_error"
                    state["consecutive_positive"] = 0
                    state["consecutive_negative"] = 0
                    log.exception("WaterNet processing error on camera %s", key)
                finally:
                    self.telemetry["currently_processing_key"] = None
                    self.telemetry["last_run_timestamp"] = datetime.now().isoformat()
                if self.cycle_delay_seconds > 0:
                    time.sleep(self.cycle_delay_seconds)
            except Exception:
                log.exception("Unexpected error in WaterNet scheduler")
                time.sleep(2.0)

    def _process_camera_job(self, camera: Dict[str, Any], frame: np.ndarray):
        """
        Executes WaterNet inference, applies road ROI, checks temporal confirmation,
        manages evidence capture, and synchronizes database state.
        """
        key = camera["camera_key"]
        state = self.camera_states[key]
        now_ts = time.time()

        # Retrieve camera specific thresholds and ROI polygon
        cfg = self.detector.get_camera_config(key)
        cov_threshold = cfg.get("water_coverage_threshold", self.default_coverage_threshold)
        min_conf = max(self.detector.min_region_confidence, cfg.get("min_confidence", self.default_min_confidence))
        if not cfg.get("enabled", True):
            state["observation_status"] = "disabled"
            return
        consec_req = cfg.get("consecutive_required", self.consecutive_required)
        clear_consec_req = cfg.get("clear_consecutive_required", self.clear_consecutive_required)
        cooldown_sec = cfg.get("cooldown_seconds", self.cooldown_seconds)

        roi_polygon = cfg.get("roi_polygon")
        has_custom_roi = bool(roi_polygon and len(roi_polygon) >= 3)
        h, w = frame.shape[:2]
        roi_mask, total_roi_pixels = self.detector._create_roi_mask(h, w, roi_polygon)

        state["has_roi"] = has_custom_roi
        state["last_processed_at"] = now_ts
        state["quality"] = visibility_metrics(frame)
        if state["quality"]["poor_visibility"]:
            state["observation_status"] = "poor_visibility"
            state["last_coverage"] = None
            state["last_prob"] = None
            state["consecutive_positive"] = 0
            state["consecutive_negative"] = 0
            return

        # Run WaterNet model prediction
        probability, inference_ms = self.detector.predict(frame, return_probability=True)

        # Telemetry tracking for inference performance
        self.telemetry["last_inference_ms"] = round(inference_ms, 1)
        self._inference_durations.append(inference_ms)
        if len(self._inference_durations) > 50:
            self._inference_durations.pop(0)
        self.telemetry["avg_inference_ms"] = round(float(np.mean(self._inference_durations)), 1)
        self.telemetry["total_inferences"] += 1
        state["last_inference_at"] = time.time()

        water_in_roi, coverage_pct, mean_prob = filter_water(
            probability, roi_mask, self.detector.water_threshold
        )
        state["last_coverage"] = coverage_pct
        state["last_prob"] = mean_prob
        state["last_processed_at"] = now_ts
        decision = screening_decision(coverage_pct, mean_prob, cov_threshold, min_conf, has_custom_roi)
        is_waterlogged = decision in ("roi_water_prediction", "suspected_waterlogging")
        state["observation_status"] = decision

        # Update per-camera temporal state
        if is_waterlogged:
            state["consecutive_positive"] += 1
            state["consecutive_negative"] = 0
            state["last_coverage"] = coverage_pct
            state["last_prob"] = mean_prob
        else:
            state["consecutive_negative"] += 1
            state["consecutive_positive"] = 0

        state["last_processed_at"] = now_ts

        # Event handling:
        # Case A: Waterlogging confirmed by consecutive observations
        if state["consecutive_positive"] >= consec_req:
            severity = self._determine_severity(coverage_pct) if has_custom_roi else "low"
            active_id = state["active_event_id"]

            # Check if evidence should be saved (new event or cooldown elapsed)
            should_capture_evidence = False
            if not active_id:
                should_capture_evidence = True
            elif (now_ts - state["last_evidence_saved"]) >= cooldown_sec:
                should_capture_evidence = True

            orig_path = None
            annot_path = None
            if should_capture_evidence:
                annotated = self._build_annotated_frame(
                    frame, water_in_roi, roi_polygon, has_custom_roi, coverage_pct, mean_prob, inference_ms
                )
                orig_path, annot_path = self._save_evidence(key, frame, annotated)
                if not orig_path or not annot_path:
                    return
                state["last_evidence_saved"] = now_ts

            # Sync event with MySQL
            event_id = self._sync_flood_event_db(
                camera=camera,
                coverage_pct=coverage_pct,
                confidence=mean_prob,
                severity=severity,
                inference_ms=inference_ms,
                evidence_path=orig_path,
                annotated_path=annot_path,
                is_cleared=False,
            )
            if event_id:
                state["observation_status"] = "roi_alert_review" if has_custom_roi else "suspected_alert_review"

        # Case B: Sustained clearing of an active flood event
        elif state["consecutive_negative"] >= clear_consec_req and state["active_event_id"] is not None:
            self._sync_flood_event_db(
                camera=camera,
                coverage_pct=0.0,
                confidence=0.0,
                severity="low",
                inference_ms=inference_ms,
                is_cleared=True,
            )

    def _build_annotated_frame(
        self,
        frame: np.ndarray,
        water_in_roi: np.ndarray,
        roi_polygon: Optional[List],
        has_custom_roi: bool,
        coverage_pct: float,
        mean_prob: float,
        inference_ms: float,
    ) -> np.ndarray:
        """Draws road ROI, translucent water mask, cyan contours, and telemetry HUD."""
        h, w = frame.shape[:2]
        annotated = render_water_outline(frame, water_in_roi)

        # 1. Road ROI polygon
        if has_custom_roi:
            roi_pts = []
            for p in roi_polygon:
                px = float(p[0])
                py = float(p[1])
                x = int(px * w if px <= 1.0 else px)
                y = int(py * h if py <= 1.0 else py)
                roi_pts.append([np.clip(x, 0, w - 1), np.clip(y, 0, h - 1)])
            cv2.polylines(annotated, [np.array(roi_pts, dtype=np.int32)], isClosed=True, color=(0, 255, 0), thickness=2)
            cv2.putText(annotated, "ROAD ROI", (roi_pts[0][0] + 5, roi_pts[0][1] + 20),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)

        # 3. HUD banner
        hud_color = (0, 0, 255) if coverage_pct >= 15.0 else (0, 165, 255)
        hud_text = f"AI WATER PREDICTION: {coverage_pct:.1f}% | PROB: {mean_prob:.2f} | {inference_ms:.0f}ms"
        cv2.rectangle(annotated, (10, 10), (w - 10, 48), (20, 20, 20), -1)
        cv2.putText(annotated, hud_text, (20, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.65, hud_color, 2)
        return annotated

    def get_monitoring_summary(self) -> Dict[str, Any]:
        """Provides real-time monitoring and throughput statistics."""
        with self.lock:
            snap = dict(self.telemetry)

        # Query MySQL for active event count
        active_cnt = 0
        total_cnt = 0
        try:
            with self._get_db_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT COUNT(*) AS total, SUM(CASE WHEN status='active' THEN 1 ELSE 0 END) AS active FROM flood_events")
                    row = cur.fetchone()
                    if row:
                        total_cnt = row["total"] or 0
                        active_cnt = row["active"] or 0
        except Exception:
            pass

        snap["estimated_full_cycle_seconds"] = round(
            snap["monitored_cameras"] * (snap["avg_inference_ms"] / 1000.0 + self.cycle_delay_seconds), 1
        )
        snap["model_loaded"] = bool(self.detector.model_loaded)
        snap["enabled"] = bool(self._running)
        snap["roi_configured_cameras"] = sum(bool(self.detector.get_camera_config(c["camera_key"]).get("roi_polygon")) for c in self.get_cameras())
        snap["total_flood_events"] = total_cnt
        snap["active_flood_events"] = active_cnt
        return snap
