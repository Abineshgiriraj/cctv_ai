import pymysql

conn = pymysql.connect(host='127.0.0.1', port=3306, user='root', password='')
cur = conn.cursor()

# Ensure tables exist in both cctv_ai and cctv_ai_dev
for db in ['cctv_ai', 'cctv_ai_dev']:
    cur.execute(f"CREATE DATABASE IF NOT EXISTS `{db}`")
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS `{db}`.`flood_camera_config` (
            id INT AUTO_INCREMENT PRIMARY KEY,
            camera_key VARCHAR(64) NOT NULL UNIQUE,
            camera_name VARCHAR(128) DEFAULT NULL,
            area_name VARCHAR(128) DEFAULT NULL,
            enabled TINYINT(1) DEFAULT 1,
            coverage_threshold FLOAT DEFAULT 15.0,
            min_confidence FLOAT DEFAULT 0.40,
            consecutive_required INT DEFAULT 3,
            cooldown_seconds INT DEFAULT 300,
            road_roi_polygon JSON DEFAULT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            INDEX idx_fcc_key (camera_key),
            INDEX idx_fcc_enabled (enabled)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """)
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS `{db}`.`flood_events` (
            id INT AUTO_INCREMENT PRIMARY KEY,
            session_id VARCHAR(64) DEFAULT NULL,
            camera_key VARCHAR(64) NOT NULL,
            camera_name VARCHAR(128) DEFAULT NULL,
            area VARCHAR(128) DEFAULT NULL,
            first_detected_at DATETIME NOT NULL,
            last_detected_at DATETIME NOT NULL,
            cleared_at DATETIME DEFAULT NULL,
            water_coverage_pct FLOAT NOT NULL DEFAULT 0.0,
            confidence FLOAT NOT NULL DEFAULT 0.0,
            severity ENUM('minor', 'moderate', 'severe') DEFAULT 'minor',
            status ENUM('active', 'cleared', 'false_positive') DEFAULT 'active',
            evidence_path VARCHAR(255) DEFAULT NULL,
            annotated_image_path VARCHAR(255) DEFAULT NULL,
            model_version VARCHAR(64) DEFAULT 'WaterNet-LinkNet-EfficientNetB4',
            consecutive_observations INT DEFAULT 1,
            inference_duration_ms FLOAT DEFAULT 0.0,
            metadata_json JSON DEFAULT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            INDEX idx_fe_cam (camera_key),
            INDEX idx_fe_status (status),
            INDEX idx_fe_detected (first_detected_at),
            INDEX idx_fe_date (first_detected_at, status)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """)
    conn.commit()
    print(f"Verified tables in {db}")

print("All database tables successfully created and verified.")
