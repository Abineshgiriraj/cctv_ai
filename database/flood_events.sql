-- Migration: database/flood_events.sql
-- Table definition for AI Road Flooding and Waterlogging Detection
-- Compatible with MySQL 5.7+ / MariaDB 10.3+ / MySQL 8.0+

CREATE TABLE IF NOT EXISTS flood_events (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    session_id VARCHAR(32) NOT NULL DEFAULT '',
    camera_key VARCHAR(128) NOT NULL,
    camera_name VARCHAR(128) NOT NULL DEFAULT '',
    area VARCHAR(128) NOT NULL DEFAULT '',
    first_detected_at DATETIME NOT NULL,
    last_detected_at DATETIME NOT NULL,
    water_coverage_pct DECIMAL(5,2) NOT NULL DEFAULT 0.00,
    confidence DECIMAL(5,4) NOT NULL DEFAULT 0.0000,
    severity VARCHAR(20) NOT NULL DEFAULT 'low',
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    evidence_path VARCHAR(255) NULL,
    annotated_image_path VARCHAR(255) NULL,
    model_version VARCHAR(64) NOT NULL DEFAULT 'yolov8n-seg',
    consecutive_observations INT NOT NULL DEFAULT 1,
    metadata_json JSON NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_flood_camera_status (camera_key, status),
    KEY idx_flood_detected (first_detected_at, last_detected_at),
    KEY idx_flood_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Optional camera ROI configuration table for flood monitoring
CREATE TABLE IF NOT EXISTS flood_camera_config (
    camera_key VARCHAR(128) PRIMARY KEY,
    enabled TINYINT(1) NOT NULL DEFAULT 1,
    water_coverage_threshold DECIMAL(5,2) NOT NULL DEFAULT 15.00,
    min_confidence DECIMAL(5,4) NOT NULL DEFAULT 0.2500,
    consecutive_required INT NOT NULL DEFAULT 3,
    clear_consecutive_required INT NOT NULL DEFAULT 5,
    cooldown_seconds INT NOT NULL DEFAULT 300,
    roi_polygon_json JSON NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
