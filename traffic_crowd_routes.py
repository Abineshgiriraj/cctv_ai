import os
from datetime import datetime
from flask import Response, jsonify, request


def _image_bytes(value):
    if not value:
        return None
    if isinstance(value, bytes) and value.startswith(b"\xff\xd8\xff"):
        return value
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8")
        except Exception:
            return None
    if isinstance(value, str):
        if not os.path.isfile(value) and os.path.isfile(os.path.join("data", value)):
            value = os.path.join("data", value)
        if os.path.isfile(value):
            try:
                with open(value, "rb") as h:
                    return h.read()
            except Exception:
                return None
    return None


def register_traffic_crowd_routes(app, detector, store_getter, camera_status_getter, allowed_keys, log):
    def get_store():
        return store_getter() if callable(store_getter) else store_getter

    def get_online_count():
        try:
            statuses = camera_status_getter()
            return sum(1 for st in statuses.values() if st.get("connected"))
        except Exception:
            return 0

    # -------------------------------------------------------------
    # 1. TRAFFIC DETECTION APIS
    # -------------------------------------------------------------

    @app.route("/analytics/traffic_summary")
    def traffic_summary():
        total_cams = len(allowed_keys())
        online_cams = get_online_count()
        data = detector.get_traffic_summary(online_cams, total_cams)
        return jsonify(data)

    @app.route("/analytics/traffic_status")
    def traffic_status():
        with detector.lock:
            snapshot = {k: dict(v) for k, v in detector.telemetry.items()}
        return jsonify({
            "ok": True,
            "cameras": snapshot,
            "timestamp": datetime.now().isoformat()
        })

    @app.route("/analytics/traffic_report")
    def traffic_report():
        store = get_store()
        if not store:
            return jsonify({"ok": False, "error": "MySQL analytics store is unavailable"}), 503

        from_date = (request.args.get("from_date") or "").strip() or None
        to_date = (request.args.get("to_date") or "").strip() or None
        from_time = (request.args.get("from_time") or "").strip() or None
        to_time = (request.args.get("to_time") or "").strip() or None
        camera_key = (request.args.get("camera_key") or request.args.get("camera_ip") or "").strip() or None
        event_type = (request.args.get("event_type") or "").strip() or None
        severity = (request.args.get("severity") or "").strip() or None
        status = (request.args.get("status") or "").strip() or None
        try:
            limit = max(1, min(int(request.args.get("limit", 250)), 1000))
        except ValueError:
            limit = 250

        where = []
        params = []
        if from_date:
            where.append("event_date >= %s")
            params.append(from_date)
        if to_date:
            where.append("event_date <= %s")
            params.append(to_date)
        if from_time:
            where.append("TIME(started_at) >= %s")
            params.append(from_time + ":00" if len(from_time) == 5 else from_time)
        if to_time:
            where.append("TIME(started_at) <= %s")
            params.append(to_time + ":59" if len(to_time) == 5 else to_time)
        if camera_key:
            where.append("camera_ip = %s")
            params.append(camera_key)
        if event_type:
            where.append("event_type = %s")
            params.append(event_type)
        if severity:
            where.append("severity = %s")
            params.append(severity)
        if status:
            where.append("status = %s")
            params.append(status)
        where_sql = ("WHERE " + " AND ".join(where)) if where else ""
        params.append(limit)

        sql = f"""
            SELECT id, camera_ip AS camera_key, event_type, severity, status,
                   vehicle_count, occupancy_pct, queue_length, threshold,
                   started_at, resolved_at, event_date, evidence_image, metadata_json
            FROM traffic_events
            {where_sql}
            ORDER BY started_at DESC
            LIMIT %s
        """

        try:
            with store._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, params)
                    rows = cur.fetchall()
        except Exception as exc:
            log.exception("Traffic report query failed: %s", exc)
            return jsonify({"ok": False, "error": str(exc)}), 500

        events = []
        for r in rows:
            events.append({
                "id": r["id"],
                "camera_key": r["camera_key"],
                "event_type": r["event_type"],
                "severity": r["severity"],
                "status": r["status"],
                "vehicle_count": r["vehicle_count"],
                "occupancy_pct": float(r["occupancy_pct"]),
                "queue_length": r["queue_length"],
                "threshold": r["threshold"],
                "started_at": r["started_at"].strftime("%Y-%m-%d %H:%M:%S") if r.get("started_at") else None,
                "resolved_at": r["resolved_at"].strftime("%Y-%m-%d %H:%M:%S") if r.get("resolved_at") else None,
                "event_date": str(r.get("event_date")),
                "evidence_image": r.get("evidence_image").decode("utf-8") if isinstance(r.get("evidence_image"), bytes) else r.get("evidence_image")
            })

        return jsonify({
            "ok": True,
            "from_date": from_date,
            "to_date": to_date,
            "total": len(events),
            "events": events
        })

    @app.route("/analytics/traffic_event_image/<int:event_id>")
    def traffic_event_image(event_id):
        store = get_store()
        if not store:
            return Response(status=404)
        try:
            with store._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT evidence_image FROM traffic_events WHERE id = %s", (event_id,))
                    row = cur.fetchone()
        except Exception:
            return Response(status=404)

        image = _image_bytes(row.get("evidence_image") if row else None)
        if not image:
            return Response(status=404)
        return Response(image, mimetype="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})

    @app.route("/analytics/traffic_config", methods=["GET", "POST"])
    def traffic_config():
        camera_key = request.args.get("camera_key") or request.form.get("camera_key")
        if request.is_json:
            camera_key = camera_key or request.json.get("camera_key")

        if not camera_key or camera_key not in allowed_keys():
            return jsonify({"ok": False, "error": "Valid camera_key is required"}), 400

        if request.method == "POST":
            payload = request.get_json(silent=True) or request.form.to_dict()
            new_cfg = {}
            if "congestion_threshold" in payload:
                new_cfg["congestion_threshold"] = max(2, int(payload["congestion_threshold"]))
            if "queue_threshold" in payload:
                new_cfg["queue_threshold"] = max(2, int(payload["queue_threshold"]))
            if "congestion_duration" in payload:
                new_cfg["congestion_duration"] = max(2, int(payload["congestion_duration"]))
            if "roi" in payload:
                new_cfg["roi"] = payload["roi"]

            ok, msg = detector.update_camera_config(camera_key, new_cfg)
            return jsonify({"ok": ok, "message": msg, "config": detector.get_camera_config(camera_key)})

        return jsonify({
            "ok": True,
            "camera_key": camera_key,
            "config": detector.get_camera_config(camera_key)
        })

    # -------------------------------------------------------------
    # 2. CROWD DETECTION APIS
    # -------------------------------------------------------------

    @app.route("/analytics/crowd_summary")
    def crowd_summary():
        total_cams = len(allowed_keys())
        online_cams = get_online_count()
        data = detector.get_crowd_summary(online_cams, total_cams)
        return jsonify(data)

    @app.route("/analytics/crowd_status")
    def crowd_status():
        with detector.lock:
            snapshot = {k: dict(v) for k, v in detector.telemetry.items()}
        return jsonify({
            "ok": True,
            "cameras": snapshot,
            "timestamp": datetime.now().isoformat()
        })

    @app.route("/analytics/crowd_report")
    def crowd_report():
        store = get_store()
        if not store:
            return jsonify({"ok": False, "error": "MySQL analytics store is unavailable"}), 503

        from_date = (request.args.get("from_date") or "").strip() or None
        to_date = (request.args.get("to_date") or "").strip() or None
        from_time = (request.args.get("from_time") or "").strip() or None
        to_time = (request.args.get("to_time") or "").strip() or None
        camera_key = (request.args.get("camera_key") or request.args.get("camera_ip") or "").strip() or None
        severity = (request.args.get("severity") or "").strip() or None
        status = (request.args.get("status") or "").strip() or None
        try:
            limit = max(1, min(int(request.args.get("limit", 250)), 1000))
        except ValueError:
            limit = 250

        where = []
        params = []
        if from_date:
            where.append("event_date >= %s")
            params.append(from_date)
        if to_date:
            where.append("event_date <= %s")
            params.append(to_date)
        if from_time:
            where.append("TIME(started_at) >= %s")
            params.append(from_time + ":00" if len(from_time) == 5 else from_time)
        if to_time:
            where.append("TIME(started_at) <= %s")
            params.append(to_time + ":59" if len(to_time) == 5 else to_time)
        if camera_key:
            where.append("camera_ip = %s")
            params.append(camera_key)
        if severity:
            where.append("severity = %s")
            params.append(severity)
        if status:
            where.append("status = %s")
            params.append(status)
        where_sql = ("WHERE " + " AND ".join(where)) if where else ""
        params.append(limit)

        sql = f"""
            SELECT id, camera_ip AS camera_key, event_type, severity, status,
                   person_count, density_score, threshold,
                   started_at, resolved_at, event_date, evidence_image, metadata_json
            FROM crowd_events
            {where_sql}
            ORDER BY started_at DESC
            LIMIT %s
        """

        try:
            with store._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, params)
                    rows = cur.fetchall()
        except Exception as exc:
            log.exception("Crowd report query failed: %s", exc)
            return jsonify({"ok": False, "error": str(exc)}), 500

        events = []
        for r in rows:
            events.append({
                "id": r["id"],
                "camera_key": r["camera_key"],
                "event_type": r["event_type"],
                "severity": r["severity"],
                "status": r["status"],
                "person_count": r["person_count"],
                "density_score": float(r["density_score"]),
                "threshold": r["threshold"],
                "started_at": r["started_at"].strftime("%Y-%m-%d %H:%M:%S") if r.get("started_at") else None,
                "resolved_at": r["resolved_at"].strftime("%Y-%m-%d %H:%M:%S") if r.get("resolved_at") else None,
                "event_date": str(r.get("event_date")),
                "evidence_image": r.get("evidence_image").decode("utf-8") if isinstance(r.get("evidence_image"), bytes) else r.get("evidence_image")
            })

        return jsonify({
            "ok": True,
            "from_date": from_date,
            "to_date": to_date,
            "total": len(events),
            "events": events
        })

    @app.route("/analytics/crowd_event_image/<int:event_id>")
    def crowd_event_image(event_id):
        store = get_store()
        if not store:
            return Response(status=404)
        try:
            with store._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT evidence_image FROM crowd_events WHERE id = %s", (event_id,))
                    row = cur.fetchone()
        except Exception:
            return Response(status=404)

        image = _image_bytes(row.get("evidence_image") if row else None)
        if not image:
            return Response(status=404)
        return Response(image, mimetype="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})

    @app.route("/analytics/crowd_config", methods=["GET", "POST"])
    def crowd_config():
        camera_key = request.args.get("camera_key") or request.form.get("camera_key")
        if request.is_json:
            camera_key = camera_key or request.json.get("camera_key")

        if not camera_key or camera_key not in allowed_keys():
            return jsonify({"ok": False, "error": "Valid camera_key is required"}), 400

        if request.method == "POST":
            payload = request.get_json(silent=True) or request.form.to_dict()
            new_cfg = {}
            if "crowd_warning_threshold" in payload:
                new_cfg["crowd_warning_threshold"] = max(2, int(payload["crowd_warning_threshold"]))
            if "crowd_critical_threshold" in payload:
                new_cfg["crowd_critical_threshold"] = max(4, int(payload["crowd_critical_threshold"]))
            if "crowd_duration" in payload:
                new_cfg["crowd_duration"] = max(2, int(payload["crowd_duration"]))
            if "roi" in payload:
                new_cfg["roi"] = payload["roi"]

            ok, msg = detector.update_camera_config(camera_key, new_cfg)
            return jsonify({"ok": ok, "message": msg, "config": detector.get_camera_config(camera_key)})

        return jsonify({
            "ok": True,
            "camera_key": camera_key,
            "config": detector.get_camera_config(camera_key)
        })

    # -------------------------------------------------------------
    # 3. TEST TRIGGER APIS (Used for automated and manual verification)
    # -------------------------------------------------------------

    @app.route("/analytics/traffic_test_event", methods=["POST"])
    def traffic_test_event():
        """Trigger a test congestion or queue alert for testing."""
        payload = request.get_json(silent=True) or request.form.to_dict()
        camera_key = payload.get("camera_key") or (allowed_keys()[0] if allowed_keys() else "test_cam")
        event_type = payload.get("event_type", "congestion")
        severity = payload.get("severity", "warning")
        count = int(payload.get("vehicle_count", 15))
        threshold = int(payload.get("threshold", 8))

        cam = next((c for c in detector.cameras.values() if c["camera_key"] == camera_key), {"camera_key": camera_key, "name": camera_key})
        detector._record_or_update_traffic_event(
            camera=cam,
            frame=None,
            event_type=event_type,
            severity=severity,
            vehicle_count=count,
            occupancy_pct=42.5,
            queue_length=6,
            threshold=threshold
        )
        return jsonify({"ok": True, "message": f"Test {event_type} event generated for {camera_key}"})

    @app.route("/analytics/crowd_test_event", methods=["POST"])
    def crowd_test_event():
        """Trigger a test crowd alert for testing."""
        payload = request.get_json(silent=True) or request.form.to_dict()
        camera_key = payload.get("camera_key") or (allowed_keys()[0] if allowed_keys() else "test_cam")
        severity = payload.get("severity", "critical")
        count = int(payload.get("person_count", 24))
        threshold = int(payload.get("threshold", 12))

        cam = next((c for c in detector.cameras.values() if c["camera_key"] == camera_key), {"camera_key": camera_key, "name": camera_key})
        detector._record_or_update_crowd_event(
            camera=cam,
            frame=None,
            event_type="overcrowding",
            severity=severity,
            person_count=count,
            density_score=68.5,
            threshold=threshold
        )
        return jsonify({"ok": True, "message": f"Test crowd event generated for {camera_key}"})
