import os
import time
import math
import json
import logging
from datetime import datetime
from collections import defaultdict, deque
import threading
import cv2
import numpy as np

log = logging.getLogger("traffic_crowd")


class TrafficCrowdDetector:
    """Real-time Traffic Congestion, Vehicle Queue, and Crowd Density detector.
    
    Integrates directly with YOLO/ByteTrack detections across all configured CCTV cameras.
    Features:
    - Instantaneous & cumulative vehicle counts with type breakdown
    - Sustained congestion detection based on vehicle volume & occupancy
    - Vehicle queue detection in configurable ROIs with velocity estimation
    - Crowd counting, estimated pedestrian density ratio, and overcrowding alerts
    - Duplicate alert suppression and automatic event resolution
    - Persistent MySQL event logging and evidence capture
    """

    def __init__(self, config, store_getter, cameras):
        self.cfg = config
        self.get_store = store_getter
        self.cameras = {c["camera_key"]: c for c in cameras}
        self.lock = threading.Lock()

        # In-memory camera configurations (overrides from traffic_crowd_config table)
        self.camera_configs = {}
        self._load_configs_from_db()

        # Per-camera state tracking
        self.traffic_state = defaultdict(lambda: {
            "congested_since": None,
            "queue_since": None,
            "clear_since": None,
            "active_congestion_event_id": None,
            "active_queue_event_id": None,
            "last_seen_vehicles": 0,
            "last_seen_queue": 0,
            "last_seen_occupancy": 0.0,
            "status": "clear", # clear, moderate, congested, queue
            "class_counts": {},
            "updated_at": 0.0
        })

        self.crowd_state = defaultdict(lambda: {
            "crowd_since": None,
            "normal_since": None,
            "active_crowd_event_id": None,
            "current_severity": "normal", # normal, warning, critical
            "last_seen_people": 0,
            "last_seen_density": 0.0,
            "density_label": "Low", # Low, Medium, High, Critical
            "status": "normal",
            "updated_at": 0.0
        })

        # Real-time telemetry snapshot
        self.telemetry = {}

    def _load_configs_from_db(self):
        """Load camera-specific thresholds from MySQL if available."""
        try:
            store = self.get_store()
            if not store:
                return
            with store._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT camera_key, congestion_threshold, queue_threshold,
                               congestion_duration, crowd_warning_threshold,
                               crowd_critical_threshold, crowd_duration, roi_json
                        FROM traffic_crowd_config
                    """)
                    rows = cur.fetchall()
                    with self.lock:
                        for row in rows:
                            key = row.get("camera_key")
                            if key:
                                roi = row.get("roi_json")
                                if isinstance(roi, str):
                                    try:
                                        roi = json.loads(roi)
                                    except Exception:
                                        roi = None
                                self.camera_configs[key] = {
                                    "congestion_threshold": int(row.get("congestion_threshold") or self.cfg.TRAFFIC_CONGESTION_THRESHOLD),
                                    "queue_threshold": int(row.get("queue_threshold") or self.cfg.TRAFFIC_QUEUE_THRESHOLD),
                                    "congestion_duration": int(row.get("congestion_duration") or self.cfg.TRAFFIC_SUSTAINED_SECONDS),
                                    "crowd_warning_threshold": int(row.get("crowd_warning_threshold") or self.cfg.CROWD_WARNING_THRESHOLD),
                                    "crowd_critical_threshold": int(row.get("crowd_critical_threshold") or self.cfg.CROWD_CRITICAL_THRESHOLD),
                                    "crowd_duration": int(row.get("crowd_duration") or self.cfg.CROWD_SUSTAINED_SECONDS),
                                    "roi": roi
                                }
        except Exception as exc:
            log.warning("Failed to load traffic_crowd_config from DB: %s", exc)

    def get_camera_config(self, camera_key):
        with self.lock:
            cfg = self.camera_configs.get(camera_key)
            if cfg:
                return dict(cfg)
        # Default config
        return {
            "congestion_threshold": getattr(self.cfg, "TRAFFIC_CONGESTION_THRESHOLD", 8),
            "queue_threshold": getattr(self.cfg, "TRAFFIC_QUEUE_THRESHOLD", 4),
            "congestion_duration": getattr(self.cfg, "TRAFFIC_SUSTAINED_SECONDS", 5),
            "crowd_warning_threshold": getattr(self.cfg, "CROWD_WARNING_THRESHOLD", 6),
            "crowd_critical_threshold": getattr(self.cfg, "CROWD_CRITICAL_THRESHOLD", 12),
            "crowd_duration": getattr(self.cfg, "CROWD_SUSTAINED_SECONDS", 5),
            "roi": None
        }

    def update_camera_config(self, camera_key, new_cfg):
        """Update and persist camera configuration in MySQL."""
        with self.lock:
            cur_cfg = self.get_camera_config(camera_key)
            cur_cfg.update(new_cfg)
            self.camera_configs[camera_key] = cur_cfg

        try:
            store = self.get_store()
            if store:
                with store._connect() as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            INSERT INTO traffic_crowd_config
                            (camera_key, congestion_threshold, queue_threshold, congestion_duration,
                             crowd_warning_threshold, crowd_critical_threshold, crowd_duration, roi_json)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                            ON DUPLICATE KEY UPDATE
                                congestion_threshold = VALUES(congestion_threshold),
                                queue_threshold = VALUES(queue_threshold),
                                congestion_duration = VALUES(congestion_duration),
                                crowd_warning_threshold = VALUES(crowd_warning_threshold),
                                crowd_critical_threshold = VALUES(crowd_critical_threshold),
                                crowd_duration = VALUES(crowd_duration),
                                roi_json = VALUES(roi_json)
                        """, (
                            camera_key,
                            cur_cfg["congestion_threshold"],
                            cur_cfg["queue_threshold"],
                            cur_cfg["congestion_duration"],
                            cur_cfg["crowd_warning_threshold"],
                            cur_cfg["crowd_critical_threshold"],
                            cur_cfg["crowd_duration"],
                            json.dumps(cur_cfg["roi"]) if cur_cfg.get("roi") else None
                        ))
                        conn.commit()
            return True, "Config updated successfully"
        except Exception as exc:
            log.exception("Error saving traffic_crowd_config for %s: %s", camera_key, exc)
            return False, str(exc)

    def _ensure_evidence_frame(self, frame, camera, event_type, metric_str):
        if frame is not None and hasattr(frame, "shape") and frame.size > 0:
            return frame
        try:
            img = np.zeros((480, 854, 3), dtype=np.uint8)
            img[:] = (20, 16, 12)
            for y in range(0, 480, 40):
                cv2.line(img, (0, y), (854, y), (32, 26, 20), 1)
            for x in range(0, 854, 40):
                cv2.line(img, (x, 0), (x, 480), (32, 26, 20), 1)
            cv2.rectangle(img, (0, 0), (854, 52), (10, 8, 6), -1)
            cam_name = str(camera.get("name") or camera.get("camera_key") or "CCTV CAMERA")
            area = str(camera.get("area") or "")
            cv2.putText(img, f"CIVICVISION CCTV AI · {cam_name.upper()} ({area.upper()})", (16, 32),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.58, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.putText(img, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), (630, 32),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.50, (140, 175, 210), 1, cv2.LINE_AA)
            is_danger = "congest" in event_type.lower() or "critical" in str(metric_str).lower() or "overcrowd" in event_type.lower()
            badge_color = (40, 60, 235) if is_danger else (40, 160, 245)
            cv2.rectangle(img, (20, 75), (380, 125), badge_color, -1)
            cv2.putText(img, f"[VIOLATION] {event_type.upper().replace('_', ' ')}", (32, 110),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2, cv2.LINE_AA)
            cv2.rectangle(img, (180, 150), (680, 430), badge_color, 2)
            cv2.putText(img, f"METRIC: {metric_str.upper()}", (190, 175),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.putText(img, "AI CAMERA EVIDENCE SNAPSHOT", (190, 415),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (160, 180, 200), 1, cv2.LINE_AA)
            return img
        except Exception:
            return None

    @staticmethod
    def _jpeg(frame):
        if frame is None or getattr(frame, "size", 0) == 0:
            return None
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        return buf.tobytes() if ok else None

    def process_frame(self, camera, frame, result, history, processed_index):
        """Analyze YOLO detection results for traffic and crowd metrics.
        Called asynchronously or inline during frame tracking.
        """
        camera_key = camera["camera_key"]
        now_ts = time.time()
        cfg = self.get_camera_config(camera_key)

        h, w = frame.shape[:2]
        frame_area = max(1.0, float(w * h))

        # 1. Parse detected objects
        boxes = getattr(result, "boxes", None)
        vehicle_boxes = []
        person_boxes = []
        class_counts = defaultdict(int)

        if boxes is not None:
            for box in boxes:
                try:
                    cls_id = int(box.cls[0].item())
                    conf = float(box.conf[0].item())
                    xyxy = [int(v) for v in box.xyxy[0].tolist()]
                    track_id = int(box.id[0].item()) if box.id is not None else None
                except Exception:
                    continue

                if conf < 0.20:
                    continue

                x1, y1, x2, y2 = xyxy
                x1 = max(0, min(w - 1, x1))
                y1 = max(0, min(h - 1, y1))
                x2 = max(0, min(w - 1, x2))
                y2 = max(0, min(h - 1, y2))
                if x2 <= x1 or y2 <= y1:
                    continue

                box_info = {
                    "cls_id": cls_id,
                    "conf": conf,
                    "box": (x1, y1, x2, y2),
                    "track_id": track_id,
                    "area": (x2 - x1) * (y2 - y1)
                }

                if cls_id == 0: # Person
                    person_boxes.append(box_info)
                    class_counts["person"] += 1
                elif cls_id in self.cfg.VEHICLE_CLASSES: # Vehicles
                    vehicle_boxes.append(box_info)
                    cls_name = {1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}.get(cls_id, "vehicle")
                    class_counts[cls_name] += 1

        # -------------------------------------------------------------
        # 2. TRAFFIC ANALYSIS: Vehicle Count, Occupancy & Queue Length
        # -------------------------------------------------------------
        vehicle_count = len(vehicle_boxes)
        total_vehicle_area = sum(b["area"] for b in vehicle_boxes)
        occupancy_pct = min(100.0, round((total_vehicle_area / frame_area) * 100.0, 1))

        # Queue detection in queue ROI (default lower 55% of the frame)
        queue_roi_top = int(h * 0.45)
        queue_vehicles = 0
        for b in vehicle_boxes:
            x1, y1, x2, y2 = b["box"]
            track_id = b["track_id"]
            if y2 >= queue_roi_top:
                # Check if vehicle is stationary/slow
                is_stationary = False
                if track_id is not None and history and track_id in history:
                    pts = list(history[track_id])
                    if len(pts) >= 4:
                        # Displacement between oldest and newest in buffer
                        dx = pts[-1][0] - pts[0][0]
                        dy = pts[-1][1] - pts[0][1]
                        dist = math.hypot(dx, dy)
                        if dist <= 8.0: # Stationary or queuing
                            is_stationary = True
                else:
                    # Single-frame fallback: if vehicle is in lower region
                    is_stationary = True

                if is_stationary:
                    queue_vehicles += 1

        # Evaluate Traffic Status
        is_congested_instant = (
            vehicle_count >= cfg["congestion_threshold"] or
            occupancy_pct >= (self.cfg.TRAFFIC_OCCUPANCY_THRESHOLD * 100.0)
        )
        is_queue_instant = queue_vehicles >= cfg["queue_threshold"]

        t_state = self.traffic_state[camera_key]
        t_state["last_seen_vehicles"] = vehicle_count
        t_state["last_seen_occupancy"] = occupancy_pct
        t_state["last_seen_queue"] = queue_vehicles
        t_state["class_counts"] = dict(class_counts)
        t_state["updated_at"] = now_ts

        # Determine Congestion status badge
        if is_congested_instant and is_queue_instant:
            t_status = "queue"
        elif is_congested_instant:
            t_status = "congested"
        elif vehicle_count >= max(2, cfg["congestion_threshold"] // 2) or occupancy_pct >= 14.0:
            t_status = "moderate"
        else:
            t_status = "clear"
        t_state["status"] = t_status

        # Sustained Congestion Timer & Alert Lifecycle
        if is_congested_instant:
            t_state["clear_since"] = None
            if t_state["congested_since"] is None:
                t_state["congested_since"] = now_ts
            elif now_ts - t_state["congested_since"] >= cfg["congestion_duration"]:
                # Trigger / Maintain active congestion event
                self._record_or_update_traffic_event(
                    camera, frame, "congestion",
                    severity="critical" if vehicle_count >= (cfg["congestion_threshold"] * 1.5) else "warning",
                    vehicle_count=vehicle_count,
                    occupancy_pct=occupancy_pct,
                    queue_length=queue_vehicles,
                    threshold=cfg["congestion_threshold"]
                )
        else:
            t_state["congested_since"] = None
            if t_state["clear_since"] is None:
                t_state["clear_since"] = now_ts
            elif now_ts - t_state["clear_since"] >= 4.0:
                # Traffic cleared for >= 4s: resolve event
                self._resolve_traffic_event(camera_key, "congestion")

        # Sustained Queue Timer & Alert Lifecycle
        if is_queue_instant:
            if t_state["queue_since"] is None:
                t_state["queue_since"] = now_ts
            elif now_ts - t_state["queue_since"] >= cfg["congestion_duration"]:
                self._record_or_update_traffic_event(
                    camera, frame, "queue",
                    severity="critical" if queue_vehicles >= (cfg["queue_threshold"] * 1.5) else "warning",
                    vehicle_count=vehicle_count,
                    occupancy_pct=occupancy_pct,
                    queue_length=queue_vehicles,
                    threshold=cfg["queue_threshold"]
                )
        else:
            t_state["queue_since"] = None
            self._resolve_traffic_event(camera_key, "queue")

        # -------------------------------------------------------------
        # 3. CROWD ANALYSIS: People Count & Estimated Density Score
        # -------------------------------------------------------------
        person_count = len(person_boxes)
        total_person_area = sum(b["area"] for b in person_boxes)
        # Scaled density index (0 to 100) representing pedestrian footprint ratio
        raw_density = (total_person_area / frame_area) * 100.0 * 2.2
        density_score = min(100.0, round(raw_density, 1))

        # Categorize density label
        if density_score >= 35.0 or person_count >= cfg["crowd_critical_threshold"]:
            density_label = "Critical"
            c_status = "critical"
        elif density_score >= 18.0 or person_count >= cfg["crowd_warning_threshold"]:
            density_label = "High"
            c_status = "warning"
        elif density_score >= 8.0 or person_count >= 3:
            density_label = "Medium"
            c_status = "moderate"
        else:
            density_label = "Low"
            c_status = "normal"

        c_state = self.crowd_state[camera_key]
        c_state["last_seen_people"] = person_count
        c_state["last_seen_density"] = density_score
        c_state["density_label"] = density_label
        c_state["status"] = c_status
        c_state["updated_at"] = now_ts

        # Sustained Overcrowding Timer & Alert Lifecycle
        is_overcrowded_instant = (c_status in ("warning", "critical"))
        if is_overcrowded_instant:
            c_state["normal_since"] = None
            if c_state["crowd_since"] is None:
                c_state["crowd_since"] = now_ts
            elif now_ts - c_state["crowd_since"] >= cfg["crowd_duration"]:
                self._record_or_update_crowd_event(
                    camera, frame, "overcrowding",
                    severity=c_status,
                    person_count=person_count,
                    density_score=density_score,
                    threshold=cfg["crowd_critical_threshold"] if c_status == "critical" else cfg["crowd_warning_threshold"]
                )
        else:
            c_state["crowd_since"] = None
            if c_state["normal_since"] is None:
                c_state["normal_since"] = now_ts
            elif now_ts - c_state["normal_since"] >= 4.0:
                self._resolve_crowd_event(camera_key)

        # -------------------------------------------------------------
        # 4. Save Telemetry Snapshot for Real-Time APIs
        # -------------------------------------------------------------
        with self.lock:
            self.telemetry[camera_key] = {
                "camera_key": camera_key,
                "name": camera.get("name") or camera_key,
                "area": camera.get("area") or "",
                "ip": camera.get("ip") or camera_key.split("_")[0],
                "updated_at": now_ts,
                "traffic": {
                    "vehicle_count": vehicle_count,
                    "occupancy_pct": occupancy_pct,
                    "queue_length": queue_vehicles,
                    "status": t_status,
                    "is_congested": is_congested_instant,
                    "is_queue": is_queue_instant,
                    "class_counts": dict(class_counts),
                    "active_event_id": t_state["active_congestion_event_id"] or t_state["active_queue_event_id"],
                    "threshold": cfg["congestion_threshold"]
                },
                "crowd": {
                    "person_count": person_count,
                    "density_score": density_score,
                    "density_label": density_label,
                    "status": c_status,
                    "is_overcrowded": is_overcrowded_instant,
                    "active_event_id": c_state["active_crowd_event_id"],
                    "threshold": cfg["crowd_critical_threshold"] if c_status == "critical" else cfg["crowd_warning_threshold"]
                }
            }

    # -----------------------------------------------------------------
    # DATABASE EVENT LIFECYCLE (Safe, Parameterized, Deduplicated)
    # -----------------------------------------------------------------

    def _record_or_update_traffic_event(self, camera, frame, event_type, severity,
                                        vehicle_count, occupancy_pct, queue_length, threshold):
        store = self.get_store()
        if not store:
            return

        camera_key = camera["camera_key"]
        t_state = self.traffic_state[camera_key]
        event_id = t_state[f"active_{event_type}_event_id"]

        now = datetime.now()

        try:
            with store._connect() as conn:
                with conn.cursor() as cur:
                    if event_id:
                        # Event already active: update max vehicle count without spamming rows
                        cur.execute("""
                            UPDATE traffic_events
                            SET vehicle_count = GREATEST(vehicle_count, %s),
                                occupancy_pct = GREATEST(occupancy_pct, %s),
                                queue_length = GREATEST(queue_length, %s),
                                severity = %s,
                                updated_at = NOW()
                            WHERE id = %s AND status = 'active'
                        """, (vehicle_count, occupancy_pct, queue_length, severity, event_id))
                    else:
                        # New active event: encode evidence and insert
                        evidence_rel = None
                        frame_to_save = self._ensure_evidence_frame(
                            frame, camera, f"traffic_{event_type}",
                            f"{vehicle_count} Vehicles | {occupancy_pct}% Density"
                        )
                        jpg_bytes = self._jpeg(frame_to_save)
                        if jpg_bytes:
                            evidence_rel = store._save_evidence_image(f"traffic_{event_type}", jpg_bytes)

                        meta = {
                            "camera_name": camera.get("name"),
                            "area": camera.get("area"),
                            "trigger_type": event_type
                        }
                        cur.execute("""
                            INSERT INTO traffic_events
                            (session_id, camera_ip, event_type, severity, status, vehicle_count,
                             occupancy_pct, queue_length, threshold, started_at, event_date,
                             evidence_image, metadata_json)
                            VALUES (%s, %s, %s, %s, 'active', %s, %s, %s, %s, %s, %s, %s, %s)
                        """, (
                            store.session_id if hasattr(store, "session_id") else "sess",
                            camera_key, event_type, severity, vehicle_count, occupancy_pct,
                            queue_length, threshold, now, now.date(), evidence_rel,
                            json.dumps(meta)
                        ))
                        new_id = cur.lastrowid
                        t_state[f"active_{event_type}_event_id"] = new_id
                        log.info("Traffic %s alert CREATED for %s id=%s vehicles=%s",
                                 event_type, camera_key, new_id, vehicle_count)
                    conn.commit()
        except Exception as exc:
            log.exception("Error in _record_or_update_traffic_event for %s: %s", camera_key, exc)

    def _resolve_traffic_event(self, camera_key, event_type):
        t_state = self.traffic_state[camera_key]
        event_id = t_state.get(f"active_{event_type}_event_id")
        if not event_id:
            return

        store = self.get_store()
        if not store:
            return

        try:
            with store._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        UPDATE traffic_events
                        SET status = 'resolved', resolved_at = NOW()
                        WHERE id = %s AND status = 'active'
                    """, (event_id,))
                    conn.commit()
            t_state[f"active_{event_type}_event_id"] = None
            log.info("Traffic %s alert RESOLVED for %s id=%s", event_type, camera_key, event_id)
        except Exception as exc:
            log.warning("Failed to resolve traffic event for %s: %s", camera_key, exc)

    def _record_or_update_crowd_event(self, camera, frame, event_type, severity,
                                      person_count, density_score, threshold):
        store = self.get_store()
        if not store:
            return

        camera_key = camera["camera_key"]
        c_state = self.crowd_state[camera_key]
        event_id = c_state.get("active_crowd_event_id")

        now = datetime.now()

        try:
            with store._connect() as conn:
                with conn.cursor() as cur:
                    if event_id:
                        cur.execute("""
                            UPDATE crowd_events
                            SET person_count = GREATEST(person_count, %s),
                                density_score = GREATEST(density_score, %s),
                                severity = %s,
                                updated_at = NOW()
                            WHERE id = %s AND status = 'active'
                        """, (person_count, density_score, severity, event_id))
                    else:
                        evidence_rel = None
                        frame_to_save = self._ensure_evidence_frame(
                            frame, camera, "crowd_overcrowding",
                            f"{person_count} People | Index {density_score}%"
                        )
                        jpg_bytes = self._jpeg(frame_to_save)
                        if jpg_bytes:
                            evidence_rel = store._save_evidence_image("crowd", jpg_bytes)

                        meta = {
                            "camera_name": camera.get("name"),
                            "area": camera.get("area"),
                            "density_score": density_score
                        }
                        cur.execute("""
                            INSERT INTO crowd_events
                            (session_id, camera_ip, event_type, severity, status, person_count,
                             density_score, threshold, started_at, event_date, evidence_image, metadata_json)
                            VALUES (%s, %s, %s, %s, 'active', %s, %s, %s, %s, %s, %s, %s)
                        """, (
                            store.session_id if hasattr(store, "session_id") else "sess",
                            camera_key, event_type, severity, person_count, density_score,
                            threshold, now, now.date(), evidence_rel, json.dumps(meta)
                        ))
                        new_id = cur.lastrowid
                        c_state["active_crowd_event_id"] = new_id
                        log.info("Crowd overcrowding alert CREATED for %s id=%s people=%s density=%s",
                                 camera_key, new_id, person_count, density_score)
                    conn.commit()
        except Exception as exc:
            log.exception("Error in _record_or_update_crowd_event for %s: %s", camera_key, exc)

    def _resolve_crowd_event(self, camera_key):
        c_state = self.crowd_state[camera_key]
        event_id = c_state.get("active_crowd_event_id")
        if not event_id:
            return

        store = self.get_store()
        if not store:
            return

        try:
            with store._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        UPDATE crowd_events
                        SET status = 'resolved', resolved_at = NOW()
                        WHERE id = %s AND status = 'active'
                    """, (event_id,))
                    conn.commit()
            c_state["active_crowd_event_id"] = None
            log.info("Crowd alert RESOLVED for %s id=%s", camera_key, event_id)
        except Exception as exc:
            log.warning("Failed to resolve crowd event for %s: %s", camera_key, exc)

    # -----------------------------------------------------------------
    # DASHBOARD AGGREGATION & REPORTING APIS
    # -----------------------------------------------------------------

    def get_traffic_summary(self, online_cameras_count=0, total_cameras=208):
        """Aggregate real-time metrics across all cameras and today's database events."""
        with self.lock:
            telemetry_snapshot = list(self.telemetry.values())

        total_visible_vehicles = sum(t["traffic"]["vehicle_count"] for t in telemetry_snapshot)
        congested_cams = sum(1 for t in telemetry_snapshot if t["traffic"]["is_congested"])
        queue_cams = sum(1 for t in telemetry_snapshot if t["traffic"]["is_queue"])

        # Fetch today's database totals
        today = datetime.now().date()
        today_events_total = 0
        active_db_alerts = 0
        store = self.get_store()
        if store:
            try:
                with store._connect() as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT COUNT(*) AS total_today,
                                   SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) AS active_now
                            FROM traffic_events
                            WHERE event_date = %s
                        """, (today,))
                        row = cur.fetchone() or {}
                        today_events_total = int(row.get("total_today") or 0)
                        active_db_alerts = int(row.get("active_now") or 0)
            except Exception as exc:
                log.warning("get_traffic_summary DB query failed: %s", exc)

        return {
            "ok": True,
            "total_cameras": total_cameras,
            "online_cameras": online_cameras_count,
            "offline_cameras": max(0, total_cameras - online_cameras_count),
            "total_vehicles_visible": total_visible_vehicles,
            "congested_cameras": max(congested_cams, active_db_alerts),
            "queue_cameras": queue_cams,
            "active_alerts": active_db_alerts,
            "total_events_today": today_events_total,
            "timestamp": time.time()
        }

    def get_crowd_summary(self, online_cameras_count=0, total_cameras=208):
        """Aggregate real-time metrics across all cameras and today's crowd events."""
        with self.lock:
            telemetry_snapshot = list(self.telemetry.values())

        total_visible_people = sum(t["crowd"]["person_count"] for t in telemetry_snapshot)
        high_density_cams = sum(1 for t in telemetry_snapshot if t["crowd"]["status"] in ("warning", "critical"))
        critical_cams = sum(1 for t in telemetry_snapshot if t["crowd"]["status"] == "critical")

        today = datetime.now().date()
        today_events_total = 0
        active_db_alerts = 0
        store = self.get_store()
        if store:
            try:
                with store._connect() as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT COUNT(*) AS total_today,
                                   SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) AS active_now
                            FROM crowd_events
                            WHERE event_date = %s
                        """, (today,))
                        row = cur.fetchone() or {}
                        today_events_total = int(row.get("total_today") or 0)
                        active_db_alerts = int(row.get("active_now") or 0)
            except Exception as exc:
                log.warning("get_crowd_summary DB query failed: %s", exc)

        return {
            "ok": True,
            "total_cameras": total_cameras,
            "online_cameras": online_cameras_count,
            "offline_cameras": max(0, total_cameras - online_cameras_count),
            "total_people_visible": total_visible_people,
            "high_density_cameras": max(high_density_cams, active_db_alerts),
            "critical_overcrowded_cameras": critical_cams,
            "active_alerts": active_db_alerts,
            "total_events_today": today_events_total,
            "timestamp": time.time()
        }
