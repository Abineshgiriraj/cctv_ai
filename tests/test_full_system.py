import urllib.request
import json
import time
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pymysql
from config import Config

def main():
    print("=== 1. DATABASE CONNECTIVITY ===")
    try:
        conn = pymysql.connect(
            host=Config.DB_HOST,
            port=Config.DB_PORT,
            user=Config.DB_USER,
            password=Config.DB_PASSWORD,
            database=Config.DB_NAME,
            cursorclass=pymysql.cursors.DictCursor
        )
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM hourly_vehicle_counts")
            r1 = cur.fetchone()["c"]
            cur.execute("SELECT COUNT(*) AS c FROM violations")
            r2 = cur.fetchone()["c"]
            cur.execute("SELECT COUNT(*) AS c FROM road_events")
            r3 = cur.fetchone()["c"]
            cur.execute("SELECT COUNT(*) AS c FROM daily_vehicle_counts")
            r4 = cur.fetchone()["c"]
        conn.close()
        print(f"Database Connected successfully to '{Config.DB_NAME}' at {Config.DB_HOST}:{Config.DB_PORT}!")
        print(f"Table records: hourly_vehicle_counts={r1}, violations={r2}, road_events={r3}, daily_vehicle_counts={r4}")
    except Exception as e:
        print("Database Error:", e)

    print("\n=== 2. STATUS BRIDGE & BACKEND HEALTH ===")
    try:
        resp = urllib.request.urlopen("http://localhost/test/video_analytics_dev/status_bridge.php", timeout=5)
        data = json.loads(resp.read().decode())
        print("status_bridge.php: HTTP 200 OK")
        print("Total cameras reported in health:", len(data.get("cameras", {})))
        models = {k: v.get("loaded", False) for k, v in data.get("advanced_models", {}).items()}
        print("Advanced Models Readiness:", models)
    except Exception as e:
        print("status_bridge error:", e)

    print("\n=== 3. REPORT API ===")
    try:
        resp = urllib.request.urlopen("http://localhost/test/video_analytics_dev/report_api.php?type=summary", timeout=5)
        report_data = json.loads(resp.read().decode())
        print("report_api.php: HTTP 200 OK, total today vehicles:", report_data.get("summary", {}).get("total_vehicles"))
    except Exception as e:
        print("report_api error:", e)

    print("\n=== 4. LIVE DASHBOARD (live.php) ===")
    try:
        resp = urllib.request.urlopen("http://localhost/test/video_analytics_dev/live.php", timeout=5)
        html = resp.read().decode("utf-8", errors="ignore")
        print("live.php: HTTP 200 OK, length:", len(html))
        has_correct_base = 'baseUrl: "http://127.0.0.1:5000"' in html or 'baseUrl: "http://localhost:5000"' in html
        print("Stream base correctly configured in HTML:", has_correct_base)
    except Exception as e:
        print("live.php error:", e)

    print("\n=== 5. CAMERA STREAM VERIFICATION PER RECORDER ===")
    # Select representative cameras
    test_cameras = [
        ("192.168.0.248", "192.168.0.248_ch25", "Chinnandi palayam (NVR 248)"),
        ("192.168.0.248", "192.168.0.248_ch5", "Sarmiyan St 5 (NVR 248)"),
        ("192.168.0.249", "192.168.0.249_ch1", "Benny Complex 1 (NVR 249)"),
        ("192.168.0.252", "192.168.0.252_ch1", "Kamatchi amman 1 (NVR 252)"),
        ("192.168.0.253", "192.168.0.253_ch13", "Old Bus Stand 1 (NVR 253)"),
        ("192.168.0.246", "192.168.0.246_ch13", "New Bus Stand 1 (NVR 246)"),
        ("192.168.0.241", "192.168.0.241_ch1", "Puspha signal (Standalone IP Camera)"),
    ]

    keys_to_activate = [k for _, k, _ in test_cameras if not k.startswith("192.168.0.241")]
    print(f"Activating representative online cameras: {keys_to_activate}")
    try:
        urllib.request.urlopen(f"http://127.0.0.1:5000/system/active_cameras?keys={','.join(keys_to_activate)}", timeout=5)
        print("Cameras activated on backend, waiting 3s for RTSP buffers...")
        time.sleep(3)
    except Exception as e:
        print("Activation error:", e)

    for recorder, key, label in test_cameras:
        url = f"http://127.0.0.1:5000/ai_snapshot/{key}?fallback=1"
        try:
            r = urllib.request.urlopen(url, timeout=6)
            data = r.read()
            source = r.headers.get("X-Camera-Frame-Source", "unknown")
            print(f"[{recorder}] {key} ({label}): SUCCESS! HTTP {r.status}, Source={source}, Size={len(data)} bytes")
        except urllib.error.HTTPError as he:
            err_body = he.read().decode("utf-8", errors="ignore")
            try:
                err_json = json.loads(err_body)
                err_msg = err_json.get("error", err_body[:80])
            except Exception:
                err_msg = err_body[:80]
            print(f"[{recorder}] {key} ({label}): HTTP {he.code} ({err_msg})")
        except Exception as e:
            print(f"[{recorder}] {key} ({label}): FAILED ({e})")

if __name__ == "__main__":
    main()
