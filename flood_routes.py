"""
Flood Routes for CivicVision Nexus.

Registers Flask endpoints for the Flood Detection reporting page and all-camera monitoring:
- GET  /analytics/flood_summary     -> Real-time KPIs, active event counts, monitored cameras, cycle time
- GET  /analytics/flood_report      -> Filtered list of confirmed flood events and evidence metadata
- GET  /analytics/flood_status      -> Per-camera runtime telemetry (online, coverage, confidence, queue)
- GET  /analytics/flood_image/<id>  -> Secure image streaming for evidence photos
- POST /analytics/flood/toggle      -> Enable / Disable all-camera background monitoring worker
"""

import os
import json
from datetime import datetime
from pathlib import Path
from flask import Response, jsonify, request, send_file


def register_flood_routes(app, worker, store_getter, cameras_getter, camera_status_getter, log):
    base_dir = Path(__file__).resolve().parent

    def get_conn():
        return worker._get_db_connection()

    # -------------------------------------------------------------
    # 1. FLOOD MONITORING SUMMARY & KPIS
    # -------------------------------------------------------------
    @app.route("/analytics/flood_summary", methods=["GET"])
    def flood_summary():
        """Returns high-level KPI metrics for the Flood Detection dashboard."""
        summary = worker.get_monitoring_summary()
        summary["ok"] = True
        return jsonify(summary)

    # -------------------------------------------------------------
    # 2. FLOOD REPORT & EVENT QUERY
    # -------------------------------------------------------------
    @app.route("/analytics/flood_report", methods=["GET"])
    def flood_report():
        """
        Returns confirmed flood events matching date, time, camera, status, and severity filters.
        """
        from_date = (request.args.get("from_date") or "").strip() or None
        to_date = (request.args.get("to_date") or "").strip() or None
        from_time = (request.args.get("from_time") or "").strip() or None
        to_time = (request.args.get("to_time") or "").strip() or None
        camera_key = (request.args.get("camera_key") or "").strip() or None
        status = (request.args.get("status") or "").strip() or None
        severity = (request.args.get("severity") or "").strip() or None

        try:
            limit = max(1, min(int(request.args.get("limit", 200)), 1000))
        except ValueError:
            limit = 200

        where = []
        params = []
        if from_date:
            where.append("DATE(first_detected_at) >= %s")
            params.append(from_date)
        if to_date:
            where.append("DATE(first_detected_at) <= %s")
            params.append(to_date)
        if from_time:
            where.append("TIME(first_detected_at) >= %s")
            params.append(from_time + ":00" if len(from_time) == 5 else from_time)
        if to_time:
            where.append("TIME(first_detected_at) <= %s")
            params.append(to_time + ":59" if len(to_time) == 5 else to_time)
        if camera_key:
            where.append("camera_key = %s")
            params.append(camera_key)
        if status:
            where.append("status = %s")
            params.append(status)
        if severity:
            where.append("severity = %s")
            params.append(severity)

        where_sql = ("WHERE " + " AND ".join(where)) if where else ""
        params.append(limit)

        sql = f"""
            SELECT id, camera_key, camera_name, area,
                   first_detected_at, last_detected_at, cleared_at,
                   water_coverage_pct, confidence, severity, status,
                   evidence_path, annotated_image_path, model_version,
                   consecutive_observations, inference_duration_ms, metadata_json
            FROM flood_events
            {where_sql}
            ORDER BY first_detected_at DESC
            LIMIT %s
        """

        try:
            with get_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, tuple(params))
                    rows = cur.fetchall()
        except Exception as exc:
            log.exception("Flood report query failed: %s", exc)
            return jsonify({"ok": False, "error": str(exc)}), 500

        events = []
        for r in rows:
            try:
                meta = json.loads(r.get("metadata_json") or "{}")
                if not isinstance(meta, dict):
                    meta = {}
            except (TypeError, ValueError):
                meta = {}
            events.append({
                "detection_scope": meta.get("detection_scope", "legacy"),
                "id": r["id"],
                "camera_key": r["camera_key"],
                "camera_name": r["camera_name"] or r["camera_key"],
                "area": r["area"] or "",
                "started_at": r["first_detected_at"].strftime("%Y-%m-%d %H:%M:%S") if r.get("first_detected_at") else None,
                "last_detected_at": r["last_detected_at"].strftime("%Y-%m-%d %H:%M:%S") if r.get("last_detected_at") else None,
                "cleared_at": r["cleared_at"].strftime("%Y-%m-%d %H:%M:%S") if r.get("cleared_at") else None,
                "water_coverage_pct": float(r["water_coverage_pct"]),
                "confidence": float(r["confidence"]),
                "severity": r["severity"],
                "status": r["status"],
                "evidence_image": r["evidence_path"],
                "annotated_image": r["annotated_image_path"],
                "model_version": r["model_version"],
                "consecutive_observations": r["consecutive_observations"],
                "inference_duration_ms": float(r["inference_duration_ms"]),
            })

        return jsonify({
            "ok": True,
            "events": events,
            "count": len(events),
        })

    # -------------------------------------------------------------
    # 3. PER-CAMERA RUNTIME TELEMETRY
    # -------------------------------------------------------------
    @app.route("/analytics/flood_status", methods=["GET"])
    def flood_status():
        """Returns runtime monitoring state across cameras."""
        with worker.lock:
            states_copy = {k: dict(v) for k, v in worker.camera_states.copy().items()}
        status = camera_status_getter()
        for cam in cameras_getter():
            key = cam["camera_key"]
            row = states_copy.setdefault(key, {})
            row["camera_name"] = cam.get("camera_name") or cam.get("name") or key
            row["online"] = bool(status.get(key, {}).get("connected"))
            if not row["online"]:
                row["observation_status"] = "offline"
            else:
                row.setdefault("observation_status", "waiting")
        return jsonify({
            "ok": True,
            "telemetry": worker.get_monitoring_summary(),
            "cameras": states_copy,
            "timestamp": datetime.now().isoformat(),
        })

    # -------------------------------------------------------------
    # 4. EVIDENCE IMAGE STREAMING (SAFE PATH CHECK)
    # -------------------------------------------------------------
    @app.route("/analytics/flood_image/<int:event_id>", methods=["GET"])
    def flood_image(event_id):
        """
        Safely streams the evidence image for a specific flood event.
        Supports query param `type=annotated` or `type=original`.
        """
        img_type = (request.args.get("type") or "original").lower()
        col = "annotated_image_path" if img_type == "annotated" else "evidence_path"

        try:
            with get_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute(f"SELECT {col} FROM flood_events WHERE id = %s", (event_id,))
                    row = cur.fetchone()
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

        if not row or not row.get(col):
            return Response("Image not recorded", status=404)

        rel_path = row[col].replace("\\", "/").lstrip("/")
        full_path = (base_dir / rel_path).resolve()

        # Security check: prevent directory traversal
        try:
            full_path.relative_to(base_dir)
        except ValueError:
            return Response("Access denied", status=403)

        if not full_path.is_file():
            return Response("File not found on disk", status=404)

        return send_file(str(full_path), mimetype="image/jpeg")

    # -------------------------------------------------------------
    # 5. TOGGLE MONITORING WORKER
    # -------------------------------------------------------------
    @app.route("/analytics/flood/toggle", methods=["POST"])
    def flood_toggle():
        """Starts or stops the all-camera WaterNet background worker."""
        data = request.get_json(silent=True) or request.form or {}
        enable = data.get("enable")
        if enable is None:
            enable = not worker._running
        else:
            enable = bool(enable)

        if enable and not worker._running:
            worker.start()
        elif not enable and worker._running:
            worker.stop()

        return jsonify({
            "ok": True,
            "running": worker._running,
            "message": f"WaterNet background worker {'started' if worker._running else 'stopped'}",
        })

    log.info("Flood detection analytics routes registered successfully.")
