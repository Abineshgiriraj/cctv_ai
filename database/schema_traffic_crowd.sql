-- Schema addition for Traffic Congestion, Vehicle Queues, and Crowd Detection
-- Preserves all existing tables and data

CREATE TABLE IF NOT EXISTS traffic_events (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    session_id VARCHAR(32) NOT NULL,
    camera_ip VARCHAR(45) NOT NULL,
    event_type VARCHAR(32) NOT NULL,
    severity VARCHAR(16) NOT NULL DEFAULT 'warning',
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    vehicle_count INT NOT NULL DEFAULT 0,
    occupancy_pct DECIMAL(5,2) NOT NULL DEFAULT 0,
    queue_length INT NOT NULL DEFAULT 0,
    threshold INT NOT NULL DEFAULT 0,
    started_at DATETIME NOT NULL,
    resolved_at DATETIME NULL,
    event_date DATE NOT NULL,
    evidence_image LONGBLOB NULL,
    metadata_json JSON NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_traffic_camera (camera_ip, status),
    KEY idx_traffic_date (event_date, event_type),
    KEY idx_traffic_started (started_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS crowd_events (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    session_id VARCHAR(32) NOT NULL,
    camera_ip VARCHAR(45) NOT NULL,
    event_type VARCHAR(32) NOT NULL,
    severity VARCHAR(16) NOT NULL DEFAULT 'warning',
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    person_count INT NOT NULL DEFAULT 0,
    density_score DECIMAL(5,2) NOT NULL DEFAULT 0,
    threshold INT NOT NULL DEFAULT 0,
    started_at DATETIME NOT NULL,
    resolved_at DATETIME NULL,
    event_date DATE NOT NULL,
    evidence_image LONGBLOB NULL,
    metadata_json JSON NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_crowd_camera (camera_ip, status),
    KEY idx_crowd_date (event_date, event_type),
    KEY idx_crowd_started (started_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS traffic_crowd_config (
    camera_key VARCHAR(45) PRIMARY KEY,
    congestion_threshold INT NOT NULL DEFAULT 8,
    queue_threshold INT NOT NULL DEFAULT 4,
    congestion_duration INT NOT NULL DEFAULT 5,
    crowd_warning_threshold INT NOT NULL DEFAULT 6,
    crowd_critical_threshold INT NOT NULL DEFAULT 12,
    crowd_duration INT NOT NULL DEFAULT 5,
    roi_json JSON NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
