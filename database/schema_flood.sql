-- Idempotent schema migration for All-Camera Flood Detection in cctv_ai_dev
-- Preserves all existing tables and data

CREATE TABLE IF NOT EXISTS flood_events (
    id BIGINT(20) UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    session_id VARCHAR(32) NOT NULL DEFAULT '',
    camera_key VARCHAR(128) NOT NULL,
    camera_name VARCHAR(128) NOT NULL DEFAULT '',
    area VARCHAR(128) NOT NULL DEFAULT '',
    first_detected_at DATETIME NOT NULL,
    last_detected_at DATETIME NOT NULL,
    cleared_at DATETIME NULL,
    water_coverage_pct DECIMAL(5,2) NOT NULL DEFAULT 0.00,
    confidence DECIMAL(5,4) NOT NULL DEFAULT 0.0000,
    severity VARCHAR(20) NOT NULL DEFAULT 'low',
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    evidence_path VARCHAR(255) NULL,
    annotated_image_path VARCHAR(255) NULL,
    model_version VARCHAR(64) NOT NULL DEFAULT 'WaterNet-LinkNet-B4',
    consecutive_observations INT(11) NOT NULL DEFAULT 1,
    inference_duration_ms DECIMAL(8,2) NOT NULL DEFAULT 0.00,
    metadata_json LONGTEXT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_flood_camera (camera_key, status),
    KEY idx_flood_status (status),
    KEY idx_flood_date (first_detected_at),
    KEY idx_flood_last_detected (last_detected_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS flood_camera_config (
    camera_key VARCHAR(128) PRIMARY KEY,
    enabled TINYINT(1) NOT NULL DEFAULT 1,
    water_coverage_threshold DECIMAL(5,2) NOT NULL DEFAULT 15.00,
    min_confidence DECIMAL(5,4) NOT NULL DEFAULT 0.4000,
    consecutive_required INT(11) NOT NULL DEFAULT 3,
    clear_consecutive_required INT(11) NOT NULL DEFAULT 5,
    cooldown_seconds INT(11) NOT NULL DEFAULT 300,
    road_roi_polygon LONGTEXT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Migration checks to ensure all required columns exist on flood_events
SET @col_cleared_at = (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'flood_events' AND COLUMN_NAME = 'cleared_at');
SET @sql_cleared_at = IF(@col_cleared_at = 0, 'ALTER TABLE flood_events ADD COLUMN cleared_at DATETIME NULL AFTER last_detected_at', 'SELECT 1');
PREPARE stmt_cleared_at FROM @sql_cleared_at;
EXECUTE stmt_cleared_at;
DEALLOCATE PREPARE stmt_cleared_at;

SET @col_inf_dur = (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'flood_events' AND COLUMN_NAME = 'inference_duration_ms');
SET @sql_inf_dur = IF(@col_inf_dur = 0, 'ALTER TABLE flood_events ADD COLUMN inference_duration_ms DECIMAL(8,2) NOT NULL DEFAULT 0.00 AFTER consecutive_observations', 'SELECT 1');
PREPARE stmt_inf_dur FROM @sql_inf_dur;
EXECUTE stmt_inf_dur;
DEALLOCATE PREPARE stmt_inf_dur;

-- Migration checks to ensure road_roi_polygon exists on flood_camera_config
SET @col_roi = (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'flood_camera_config' AND COLUMN_NAME = 'road_roi_polygon');
SET @sql_roi = IF(@col_roi = 0, 'ALTER TABLE flood_camera_config ADD COLUMN road_roi_polygon LONGTEXT NULL AFTER cooldown_seconds', 'SELECT 1');
PREPARE stmt_roi FROM @sql_roi;
EXECUTE stmt_roi;
DEALLOCATE PREPARE stmt_roi;
