"""
FloodDetector Module for CivicVision Nexus.

Core AI-based road waterlogging and flooding detection engine.
Features:
- Configurable per-camera pilot execution (5-10 cameras or custom list)
- Camera-specific Road Region of Interest (ROI) polygon masking
- YOLOv8 Segmentation inference with custom flood_water model
- Water coverage percentage calculation restricted strictly to road ROI
- Consecutive observation confirmation to eliminate temporary reflections/puddles
- Event state management (Active / Cleared) preventing duplicate records
- Evidence image capture (original and annotated) saved to data/flood_evidence/YYYY/MM/DD/
- Parameterized MySQL logging with transaction safety
"""

import os
import time
import json
import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

import cv2
import numpy as np
import pymysql

log = logging.getLogger("flood_detector")


class FloodDetector:
    def __init__(
        self,
        model_path: Optional[str] = None,
        db_config: Optional[Dict[str, Any]] = None,
        base_dir: Optional[str] = None,
        device: str = "cpu",
        imgsz: int = 320,
        default_coverage_threshold: float = 15.0,
        default_min_confidence: float = 0.25,
        default_consecutive_required: int = 3,
        default_clear_consecutive_required: int = 5,
        default_cooldown_seconds: int = 300,
    ):
        self.base_dir = Path(base_dir) if base_dir else Path(__file__).resolve().parent
        self.device = device
        self.imgsz = imgsz
        self.default_coverage_threshold = default_coverage_threshold
        self.default_min_confidence = default_min_confidence
        self.default_consecutive_required = default_consecutive_required
        self.default_clear_consecutive_required = default_clear_consecutive_required
        self.default_cooldown_seconds = default_cooldown_seconds

        self.evidence_dir = self.base_dir / "data" / "flood_evidence"
        self.evidence_dir.mkdir(parents=True, exist_ok=True)

        self.db_config = db_config or {
            "host": os.getenv("DB_HOST", "127.0.0.1"),
            "port": int(os.getenv("DB_PORT", 3306)),
            "user": os.getenv("DB_USER", "root"),
            "password": os.getenv("DB_PASSWORD", ""),
            "database": os.getenv("DB_NAME", "cctv_ai_dev"),
        }

        # Resolve model path
        candidate_model = model_path or os.getenv("FLOOD_MODEL_PATH")
        if not candidate_model:
            preferred = self.base_dir / "models" / "flood_water_best.pt"
            fallback = self.base_dir / "models" / "yolov8n-seg.pt"
            candidate_model = str(preferred if preferred.exists() else fallback)
        self.model_path = candidate_model
        self.model = None
        self.model_loaded = False
        self.lock = threading.Lock()

        # Camera configurations (ROI, thresholds, status)
        self.camera_configs: Dict[str, Dict[str, Any]] = {}
        # Camera runtime states
        self.camera_states: Dict[str, Dict[str, Any]] = {}
        # Active MySQL event IDs
        self.active_events: Dict[str, int] = {}

        self._load_model()
        self._load_camera_configs_from_db()

    def _load_model(self):
        try:
            from ultralytics import YOLO
            if not os.path.exists(self.model_path):
                log.warning("Flood model unavailable at path: %s", self.model_path)
                self.model_loaded = False
                return
            self.model = YOLO(self.model_path)
            self.model_loaded = True
            log.info("Flood model loaded successfully from %s (device=%s)", self.model_path, self.device)
        except Exception as exc:
            log.exception("Flood model failed to load: %s", exc)
            self.model_loaded = False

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

    def _load_camera_configs_from_db(self):
        """Loads camera ROI and threshold configs from flood_camera_config table."""
        try:
            with self._get_db_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT camera_key, enabled, water_coverage_threshold,
                               min_confidence, consecutive_required, clear_consecutive_required,
                               cooldown_seconds, roi_polygon_json
                        FROM flood_camera_config
                    """)
                    rows = cur.fetchall()
                    with self.lock:
                        for row in rows:
                            ck = row["camera_key"]
                            roi_raw = row.get("roi_polygon_json")
                            roi_poly = None
                            if roi_raw:
                                try:
                                    roi_poly = json.loads(roi_raw) if isinstance(roi_raw, str) else roi_raw
                                except Exception:
                                    roi_poly = None
                            self.camera_configs[ck] = {
                                "enabled": bool(row["enabled"]),
                                "water_coverage_threshold": float(row["water_coverage_threshold"]),
                                "min_confidence": float(row["min_confidence"]),
                                "consecutive_required": int(row["consecutive_required"]),
                                "clear_consecutive_required": int(row["clear_consecutive_required"]),
                                "cooldown_seconds": int(row["cooldown_seconds"]),
                                "roi_polygon": roi_poly,
                            }
            log.info("Loaded %d flood camera configurations from database", len(self.camera_configs))
        except Exception as exc:
            log.warning("Could not load flood_camera_config from DB (will use defaults): %s", exc)

    def set_camera_roi(
        self,
        camera_key: str,
        roi_polygon: List[Tuple[float, float]],
        enabled: bool = True,
        water_coverage_threshold: Optional[float] = None,
        min_confidence: Optional[float] = None,
        consecutive_required: Optional[int] = None,
        cooldown_seconds: Optional[int] = None,
        persist_to_db: bool = True,
    ):
        """
        Configure ROI polygon for a camera.
        roi_polygon: List of normalized points [(x1, y1), (x2, y2), ...] between 0.0 and 1.0.
        """
        with self.lock:
            cfg = self.camera_configs.get(camera_key, {
                "enabled": enabled,
                "water_coverage_threshold": water_coverage_threshold or self.default_coverage_threshold,
                "min_confidence": min_confidence or self.default_min_confidence,
                "consecutive_required": consecutive_required or self.default_consecutive_required,
                "clear_consecutive_required": self.default_clear_consecutive_required,
                "cooldown_seconds": cooldown_seconds or self.default_cooldown_seconds,
            })
            cfg["enabled"] = enabled
            cfg["roi_polygon"] = roi_polygon
            if water_coverage_threshold is not None:
                cfg["water_coverage_threshold"] = water_coverage_threshold
            if min_confidence is not None:
                cfg["min_confidence"] = min_confidence
            if consecutive_required is not None:
                cfg["consecutive_required"] = consecutive_required
            if cooldown_seconds is not None:
                cfg["cooldown_seconds"] = cooldown_seconds
            self.camera_configs[camera_key] = cfg

        log.info("Flood detection enabled for camera: %s (ROI vertices=%d)", camera_key, len(roi_polygon) if roi_polygon else 0)

        if persist_to_db:
            try:
                roi_json_str = json.dumps(roi_polygon) if roi_polygon else None
                with self._get_db_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            INSERT INTO flood_camera_config (
                                camera_key, enabled, water_coverage_threshold, min_confidence,
                                consecutive_required, clear_consecutive_required, cooldown_seconds, roi_polygon_json
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                            ON DUPLICATE KEY UPDATE
                                enabled=VALUES(enabled),
                                water_coverage_threshold=VALUES(water_coverage_threshold),
                                min_confidence=VALUES(min_confidence),
                                consecutive_required=VALUES(consecutive_required),
                                clear_consecutive_required=VALUES(clear_consecutive_required),
                                cooldown_seconds=VALUES(cooldown_seconds),
                                roi_polygon_json=VALUES(roi_polygon_json)
                        """, (
                            camera_key,
                            1 if cfg["enabled"] else 0,
                            cfg["water_coverage_threshold"],
                            cfg["min_confidence"],
                            cfg["consecutive_required"],
                            cfg["clear_consecutive_required"],
                            cfg["cooldown_seconds"],
                            roi_json_str,
                        ))
                    conn.commit()
            except Exception as exc:
                log.warning("Could not persist flood_camera_config to DB for %s: %s", camera_key, exc)

    def get_camera_config(self, camera_key: str) -> Dict[str, Any]:
        with self.lock:
            if camera_key in self.camera_configs:
                return dict(self.camera_configs[camera_key])
        return {
            "enabled": True,
            "water_coverage_threshold": self.default_coverage_threshold,
            "min_confidence": self.default_min_confidence,
            "consecutive_required": self.default_consecutive_required,
            "clear_consecutive_required": self.default_clear_consecutive_required,
            "cooldown_seconds": self.default_cooldown_seconds,
            "roi_polygon": None,
        }

    def _get_camera_state(self, camera_key: str) -> Dict[str, Any]:
        with self.lock:
            if camera_key not in self.camera_states:
                self.camera_states[camera_key] = {
                    "consecutive_positive": 0,
                    "consecutive_negative": 0,
                    "last_evidence_time": 0.0,
                    "active_event_id": None,
                    "first_detected_at": None,
                    "last_detected_at": None,
                    "last_coverage": 0.0,
                    "last_confidence": 0.0,
                    "status": "clear",
                }
            return self.camera_states[camera_key]

    def _calculate_severity(self, coverage_pct: float) -> str:
        if coverage_pct >= 60.0:
            return "critical"
        elif coverage_pct >= 35.0:
            return "high"
        elif coverage_pct >= 20.0:
            return "medium"
        return "low"

    def _create_roi_mask(self, h: int, w: int, roi_polygon: Optional[List[Tuple[float, float]]]) -> Tuple[np.ndarray, int]:
        mask = np.zeros((h, w), dtype=np.uint8)
        if not roi_polygon or len(roi_polygon) < 3:
            return mask, 0

        pts = []
        for p in roi_polygon:
            px = int(np.clip(p[0] * w if p[0] <= 1.0 else p[0], 0, w - 1))
            py = int(np.clip(p[1] * h if p[1] <= 1.0 else p[1], 0, h - 1))
            pts.append([px, py])

        pts_arr = np.array([pts], dtype=np.int32)
        cv2.fillPoly(mask, pts_arr, 255)
        roi_pixels = int(cv2.countNonZero(mask))
        return mask, roi_pixels

    def _save_evidence(
        self,
        camera_key: str,
        frame: np.ndarray,
        annotated_frame: Optional[np.ndarray] = None,
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Saves original and annotated evidence images to data/flood_evidence/YYYY/MM/DD/.
        Returns relative paths from base_dir.
        """
        now = datetime.now()
        date_folder = self.evidence_dir / now.strftime("%Y") / now.strftime("%m") / now.strftime("%d")
        date_folder.mkdir(parents=True, exist_ok=True)

        safe_cam = camera_key.replace("/", "_").replace("\\", "_").replace(":", "_").replace(".", "_")
        time_tag = now.strftime("%Y%m%d_%H%M%S")
        prefix = f"{safe_cam}_{time_tag}"

        orig_filename = f"{prefix}_orig.jpg"
        orig_path = date_folder / orig_filename
        rel_orig = f"data/flood_evidence/{now.strftime('%Y')}/{now.strftime('%m')}/{now.strftime('%d')}/{orig_filename}"

        rel_annot = None
        try:
            cv2.imwrite(str(orig_path), frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if annotated_frame is not None:
                annot_filename = f"{prefix}_annot.jpg"
                annot_path = date_folder / annot_filename
                cv2.imwrite(str(annot_path), annotated_frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                rel_annot = f"data/flood_evidence/{now.strftime('%Y')}/{now.strftime('%m')}/{now.strftime('%d')}/{annot_filename}"
            log.info("Evidence image saved: %s", rel_orig)
            return rel_orig, rel_annot
        except Exception as exc:
            log.exception("Failed to write flood evidence images: %s", exc)
            return None, None

    def _record_event_in_db(
        self,
        camera: Dict[str, Any],
        coverage_pct: float,
        confidence: float,
        severity: str,
        evidence_path: Optional[str],
        annotated_path: Optional[str],
        is_new_event: bool,
        active_event_id: Optional[int],
    ) -> Optional[int]:
        now = datetime.now()
        camera_key = camera.get("camera_key", "")
        camera_name = camera.get("camera_name", camera_key)
        area = camera.get("area_name", camera.get("area", ""))
        model_version = Path(self.model_path).name

        try:
            with self._get_db_connection() as conn:
                with conn.cursor() as cur:
                    if is_new_event or not active_event_id:
                        cur.execute("""
                            INSERT INTO flood_events (
                                session_id, camera_key, camera_name, area,
                                first_detected_at, last_detected_at, water_coverage_pct,
                                confidence, severity, status, evidence_path,
                                annotated_image_path, model_version, consecutive_observations
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'active', %s, %s, %s, 1)
                        """, (
                            "flood_session",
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
                            model_version,
                        ))
                        event_id = cur.lastrowid
                        conn.commit()
                        log.info("Flood event inserted in MySQL: id=%s camera=%s coverage=%.1f%% severity=%s",
                                 event_id, camera_key, coverage_pct, severity)
                        return event_id
                    else:
                        # Update ongoing active event
                        update_sql = """
                            UPDATE flood_events
                            SET last_detected_at = %s,
                                water_coverage_pct = %s,
                                confidence = %s,
                                severity = %s,
                                consecutive_observations = consecutive_observations + 1
                        """
                        params = [now, coverage_pct, confidence, severity]
                        if evidence_path:
                            update_sql += ", evidence_path = %s, annotated_image_path = %s"
                            params.extend([evidence_path, annotated_path])
                        update_sql += " WHERE id = %s AND status = 'active'"
                        params.append(active_event_id)

                        cur.execute(update_sql, tuple(params))
                        conn.commit()
                        log.info("Flood event updated in MySQL: id=%s camera=%s coverage=%.1f%%",
                                 active_event_id, camera_key, coverage_pct)
                        return active_event_id
        except Exception as exc:
            log.exception("Flood processing error during MySQL update: %s", exc)
            return active_event_id

    def _mark_event_cleared(self, event_id: int, camera_key: str):
        now = datetime.now()
        try:
            with self._get_db_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        UPDATE flood_events
                        SET status = 'cleared',
                            last_detected_at = %s,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = %s
                    """, (now, event_id))
                conn.commit()
            log.info("Flood event cleared: id=%s camera=%s", event_id, camera_key)
        except Exception as exc:
            log.exception("Error clearing flood event %s: %s", event_id, exc)

    def process_camera_frame(
        self,
        camera: Dict[str, Any],
        frame: np.ndarray,
    ) -> Dict[str, Any]:
        """
        Main processing pipeline for a single camera frame.
        """
        camera_key = camera.get("camera_key", "")
        if not camera_key or frame is None or frame.size == 0:
            return {"status": "skipped", "reason": "empty_frame_or_key"}

        cfg = self.get_camera_config(camera_key)
        if not cfg["enabled"]:
            return {"status": "disabled", "camera_key": camera_key}

        roi_polygon = cfg.get("roi_polygon")
        if not roi_polygon or len(roi_polygon) < 3:
            log.warning("ROI missing for camera: %s. Skipping flood detection.", camera_key)
            return {
                "status": "warning",
                "camera_key": camera_key,
                "reason": "missing_road_roi",
            }

        h, w = frame.shape[:2]
        roi_mask, total_roi_pixels = self._create_roi_mask(h, w, roi_polygon)
        if total_roi_pixels == 0:
            return {"status": "warning", "camera_key": camera_key, "reason": "empty_roi_mask"}

        if not self.model_loaded or self.model is None:
            return {"status": "error", "camera_key": camera_key, "reason": "flood_model_not_loaded"}

        # Run model inference on frame
        t0 = time.perf_counter()
        results = self.model.predict(
            source=frame,
            classes=[0],  # flood_water
            conf=cfg["min_confidence"],
            imgsz=self.imgsz,
            device=self.device,
            verbose=False,
        )
        inference_ms = (time.perf_counter() - t0) * 1000.0

        # Extract flood water mask
        water_mask = np.zeros((h, w), dtype=np.uint8)
        confidences = []

        if results and len(results) > 0 and results[0].masks is not None:
            res = results[0]
            masks_data = res.masks.data.cpu().numpy()  # [N, H_out, W_out]
            boxes_conf = res.boxes.conf.cpu().numpy() if res.boxes is not None else []

            for idx, m in enumerate(masks_data):
                m_resized = cv2.resize(m.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
                water_mask = cv2.bitwise_or(water_mask, (m_resized * 255).astype(np.uint8))
                if idx < len(boxes_conf):
                    confidences.append(float(boxes_conf[idx]))

        avg_confidence = float(np.mean(confidences)) if confidences else 0.0

        # Calculate water pixels inside the road ROI only
        water_in_roi = cv2.bitwise_and(water_mask, roi_mask)
        water_pixels = int(cv2.countNonZero(water_in_roi))

        water_coverage_pct = round((water_pixels / float(total_roi_pixels)) * 100.0, 2)

        # Threshold evaluation
        is_water_detected = (
            water_coverage_pct >= cfg["water_coverage_threshold"]
            and (avg_confidence >= cfg["min_confidence"] or water_coverage_pct >= 25.0)
        )

        state = self._get_camera_state(camera_key)
        now_ts = time.time()

        if is_water_detected:
            log.info("Floodwater detected: camera=%s coverage=%.1f%% (threshold=%.1f%%) conf=%.2f (inf=%.1fms)",
                     camera_key, water_coverage_pct, cfg["water_coverage_threshold"], avg_confidence, inference_ms)
            state["consecutive_positive"] += 1
            state["consecutive_negative"] = 0
            state["last_coverage"] = water_coverage_pct
            state["last_confidence"] = avg_confidence
        else:
            state["consecutive_negative"] += 1
            state["consecutive_positive"] = 0

        result_payload = {
            "camera_key": camera_key,
            "status": "monitored",
            "coverage_pct": water_coverage_pct,
            "confidence": avg_confidence,
            "consecutive_positive": state["consecutive_positive"],
            "consecutive_negative": state["consecutive_negative"],
            "inference_ms": round(inference_ms, 2),
            "event_action": "none",
        }

        # Check positive confirmation condition
        if state["consecutive_positive"] >= cfg["consecutive_required"]:
            severity = self._calculate_severity(water_coverage_pct)
            active_id = state["active_event_id"]
            is_new = active_id is None

            # Check evidence cooldown
            time_since_evidence = now_ts - state["last_evidence_time"]
            should_capture_evidence = is_new or (time_since_evidence >= cfg["cooldown_seconds"])

            ev_path, annot_path = None, None
            if should_capture_evidence:
                # Prepare annotated frame with green ROI line and cyan/blue water mask overlay
                annotated = frame.copy()
                # Draw ROI border
                roi_pts = []
                for p in roi_polygon:
                    roi_pts.append([
                        int(np.clip(p[0] * w if p[0] <= 1.0 else p[0], 0, w - 1)),
                        int(np.clip(p[1] * h if p[1] <= 1.0 else p[1], 0, h - 1)),
                    ])
                cv2.polylines(annotated, [np.array(roi_pts, dtype=np.int32)], isClosed=True, color=(0, 255, 0), thickness=2)

                # Overlay water mask inside ROI in blue
                colored_water = np.zeros_like(frame)
                colored_water[:, :, 0] = water_in_roi  # Blue channel
                cv2.addWeighted(colored_water, 0.45, annotated, 0.85, 0, annotated)

                # Add text banner
                banner = f"FLOOD CONFIRMED: {water_coverage_pct:.1f}% ({severity.upper()})"
                cv2.putText(annotated, banner, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 2)

                ev_path, annot_path = self._save_evidence(camera_key, frame, annotated)
                state["last_evidence_time"] = now_ts

            if is_new:
                log.info("Flood event confirmed for %s! Coverage: %.1f%%, Severity: %s", camera_key, water_coverage_pct, severity)
                event_id = self._record_event_in_db(
                    camera=camera,
                    coverage_pct=water_coverage_pct,
                    confidence=avg_confidence,
                    severity=severity,
                    evidence_path=ev_path,
                    annotated_path=annot_path,
                    is_new_event=True,
                    active_event_id=None,
                )
                state["active_event_id"] = event_id
                state["status"] = "flooded"
                result_payload["event_action"] = "confirmed_new"
                result_payload["event_id"] = event_id
            else:
                # Update existing active event
                self._record_event_in_db(
                    camera=camera,
                    coverage_pct=water_coverage_pct,
                    confidence=avg_confidence,
                    severity=severity,
                    evidence_path=ev_path,
                    annotated_path=annot_path,
                    is_new_event=False,
                    active_event_id=active_id,
                )
                result_payload["event_action"] = "updated_active"
                result_payload["event_id"] = active_id

        # Check clearance condition
        elif state["active_event_id"] is not None and state["consecutive_negative"] >= cfg["clear_consecutive_required"]:
            log.info("Consistently negative observations reached. Clearing flood event id=%s for camera %s",
                     state["active_event_id"], camera_key)
            self._mark_event_cleared(state["active_event_id"], camera_key)
            result_payload["event_action"] = "cleared"
            result_payload["cleared_event_id"] = state["active_event_id"]
            state["active_event_id"] = None
            state["status"] = "clear"

        return result_payload

    def preview_frame_inference(
        self,
        camera: Dict[str, Any],
        frame: np.ndarray,
        save_test_evidence: bool = True,
        evidence_cooldown_seconds: float = 30.0,
    ) -> Dict[str, Any]:
        """
        Inference-only testing method for live CCTV verification.
        - Accepts live frame from existing OpenCV camera buffer.
        - Runs YOLOv8 flood_water segmentation without modifying MySQL flood_events or active tables.
        - Extracts mask, applies camera Road ROI, computes actual confidence and coverage %.
        - Does NOT hide false-positives or alter confidence.
        - Generates annotated visualization (ROI line, water polygon boundary & overlay).
        - Saves test outputs to data/flood_test_outputs/ under configurable cooldown.
        """
        camera_key = camera.get("camera_key", "")
        if not camera_key or frame is None or frame.size == 0:
            return {"status": "Camera offline", "error": "No camera frame available"}

        if not self.model_loaded or self.model is None:
            return {"status": "Model unavailable", "error": "Flood model not loaded"}

        cfg = self.get_camera_config(camera_key)
        roi_polygon = cfg.get("roi_polygon")
        h, w = frame.shape[:2]

        # Use full frame if ROI not explicitly configured, but flag warning
        has_custom_roi = bool(roi_polygon and len(roi_polygon) >= 3)
        if has_custom_roi:
            roi_mask, total_roi_pixels = self._create_roi_mask(h, w, roi_polygon)
        else:
            roi_mask = np.full((h, w), 255, dtype=np.uint8)
            total_roi_pixels = h * w

        t0 = time.perf_counter()
        try:
            results = self.model.predict(
                source=frame,
                classes=[0],  # flood_water
                conf=cfg.get("min_confidence", 0.15),
                imgsz=self.imgsz,
                device=self.device,
                verbose=False,
            )
        except Exception as exc:
            log.exception("Preview inference error on %s: %s", camera_key, exc)
            return {"status": "Processing error", "error": str(exc)}

        inference_ms = (time.perf_counter() - t0) * 1000.0

        water_mask = np.zeros((h, w), dtype=np.uint8)
        confidences = []
        polygon_contours = []

        if results and len(results) > 0 and results[0].masks is not None:
            res = results[0]
            masks_data = res.masks.data.cpu().numpy()
            boxes_conf = res.boxes.conf.cpu().numpy() if res.boxes is not None else []

            for idx, m in enumerate(masks_data):
                m_resized = cv2.resize(m.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
                water_mask = cv2.bitwise_or(water_mask, (m_resized * 255).astype(np.uint8))
                if idx < len(boxes_conf):
                    confidences.append(float(boxes_conf[idx]))

        avg_confidence = float(np.mean(confidences)) if confidences else 0.0

        # Restrict water pixels to Road ROI
        water_in_roi = cv2.bitwise_and(water_mask, roi_mask)
        water_pixels = int(cv2.countNonZero(water_in_roi))
        coverage_pct = round((water_pixels / float(total_roi_pixels)) * 100.0, 2) if total_roi_pixels > 0 else 0.0

        # Find contours of water region for drawing boundaries
        contours, _ = cv2.findContours(water_in_roi, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        # Build Annotated Frame
        annotated = frame.copy()

        # 1. Draw Road ROI if configured
        if has_custom_roi:
            roi_pts = []
            for p in roi_polygon:
                roi_pts.append([
                    int(np.clip(p[0] * w if p[0] <= 1.0 else p[0], 0, w - 1)),
                    int(np.clip(p[1] * h if p[1] <= 1.0 else p[1], 0, h - 1)),
                ])
            cv2.polylines(annotated, [np.array(roi_pts, dtype=np.int32)], isClosed=True, color=(0, 255, 0), thickness=2)
            cv2.putText(annotated, "ROAD ROI", (roi_pts[0][0] + 5, roi_pts[0][1] + 20),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)

        # 2. Draw Cyan/Blue Water Mask overlay
        if water_pixels > 0:
            colored_mask = np.zeros_like(frame)
            colored_mask[:, :, 0] = water_in_roi  # Blue channel
            cv2.addWeighted(colored_mask, 0.45, annotated, 0.85, 0, annotated)
            # Draw water boundary line in bright cyan
            cv2.drawContours(annotated, contours, -1, (255, 255, 0), 2)

        # 3. Add telemetry HUD banner
        if coverage_pct >= cfg.get("water_coverage_threshold", 15.0):
            det_status = "Potential waterlogging detected"
            hud_color = (0, 0, 255) # Red
        elif water_pixels > 0:
            det_status = "Minor surface water / reflection"
            hud_color = (0, 165, 255) # Orange
        else:
            det_status = "No floodwater detected"
            hud_color = (0, 255, 0) # Green

        hud_text = f"WATERLOGGING TEST: {coverage_pct:.1f}% | CONF: {avg_confidence:.2f} | {inference_ms:.0f}ms"
        cv2.rectangle(annotated, (10, 10), (w - 10, 48), (20, 20, 20), -1)
        cv2.putText(annotated, hud_text, (20, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.65, hud_color, 2)

        # Encode preview frames to JPEG base64 for real-time web transmission
        _, orig_encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        _, annot_encoded = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 80])

        import base64
        orig_b64 = base64.b64encode(orig_encoded.tobytes()).decode("ascii")
        annot_b64 = base64.b64encode(annot_encoded.tobytes()).decode("ascii")

        # Handle test evidence saving with cooldown
        saved_test_path = None
        now_ts = time.time()
        last_test_save = getattr(self, "_last_test_save_time", {})
        if not hasattr(self, "_last_test_save_time"):
            self._last_test_save_time = {}

        if save_test_evidence and coverage_pct >= 5.0:
            last_save = self._last_test_save_time.get(camera_key, 0.0)
            if now_ts - last_save >= evidence_cooldown_seconds:
                test_out_dir = self.base_dir / "data" / "flood_test_outputs" / datetime.now().strftime("%Y%m%d")
                test_out_dir.mkdir(parents=True, exist_ok=True)
                time_str = datetime.now().strftime("%H%M%S")
                safe_cam = camera_key.replace(".", "_").replace("/", "_")
                orig_file = test_out_dir / f"{safe_cam}_{time_str}_orig.jpg"
                annot_file = test_out_dir / f"{safe_cam}_{time_str}_annot.jpg"
                cv2.imwrite(str(orig_file), frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                cv2.imwrite(str(annot_file), annotated, [cv2.IMWRITE_JPEG_QUALITY, 85])
                self._last_test_save_time[camera_key] = now_ts
                saved_test_path = f"data/flood_test_outputs/{datetime.now().strftime('%Y%m%d')}/{annot_file.name}"
                log.info("Saved flood test snapshot for %s: %s", camera_key, saved_test_path)

        return {
            "status": det_status,
            "camera_key": camera_key,
            "camera_name": camera.get("camera_name", camera_key),
            "area_name": camera.get("area_name", ""),
            "has_roi": has_custom_roi,
            "predicted_class": "flood_water" if water_pixels > 0 else "none",
            "confidence": round(avg_confidence, 4),
            "water_coverage_pct": coverage_pct,
            "water_pixels": water_pixels,
            "total_roi_pixels": total_roi_pixels,
            "inference_duration_ms": round(inference_ms, 1),
            "processed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "saved_evidence_path": saved_test_path,
            "orig_image_b64": orig_b64,
            "annot_image_b64": annot_b64,
        }

