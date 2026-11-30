<?php
require __DIR__ . '/ui_common.php';
$today = date('Y-m-d');
render_page_start('flood', 'Flood Detection', 'Automated CCTV road waterlogging and flood monitoring with WaterNet AI segmentation photographic evidence.');
?>

<!-- KPI Metrics Overview -->
<div class="operator-summary road-summary">
    <article class="operator-kpi">
        <span class="kpi-icon" style="color:#38bdf8;background:rgba(56,189,248,0.12)"><i class="bi bi-water"></i></span>
        <div>
            <small>TOTAL FLOOD EVENTS</small>
            <strong id="kpiTotalEvents">0</strong>
            <p>AI-generated alerts</p>
        </div>
    </article>
    <article class="operator-kpi">
        <span class="kpi-icon" style="color:#f87171;background:rgba(248,113,113,0.12)"><i class="bi bi-exclamation-diamond-fill"></i></span>
        <div>
            <small>ACTIVE AI ALERTS</small>
            <strong id="kpiActiveEvents">0</strong>
            <p>AI alerts requiring visual review</p>
        </div>
    </article>
    <article class="operator-kpi">
        <span class="kpi-icon" style="color:#34d399;background:rgba(52,211,153,0.12)"><i class="bi bi-camera-video"></i></span>
        <div>
            <small>CAMERAS SCHEDULED</small>
            <strong id="kpiCamerasMonitored">0</strong>
            <p id="kpiCamerasSub">Across CCTV network</p>
        </div>
    </article>
    <article class="operator-kpi">
        <span class="kpi-icon" style="color:#a78bfa;background:rgba(167,139,250,0.12)"><i class="bi bi-images"></i></span>
        <div>
            <small>CAPTURED EVIDENCE</small>
            <strong id="kpiTotalPhotos">0</strong>
            <p>Dual-frame captures</p>
        </div>
    </article>
</div>

<!-- Search & Filter Controls -->
<article class="report-panel" id="flood">
    <div class="report-filter-grid">
        <div class="report-field">
            <label for="reportFromDate">FROM DATE</label>
            <input type="date" id="reportFromDate" value="<?= e($today) ?>">
        </div>
        <div class="report-field">
            <label for="reportToDate">TO DATE</label>
            <input type="date" id="reportToDate" value="<?= e($today) ?>">
        </div>
        <div class="report-field">
            <label for="reportFromTime">FROM TIME</label>
            <input type="time" id="reportFromTime" value="00:00">
        </div>
        <div class="report-field">
            <label for="reportToTime">TO TIME</label>
            <input type="time" id="reportToTime" value="23:59">
        </div>
        <div class="report-field">
            <label for="reportCamera">CAMERA / AREA</label>
            <select id="reportCamera">
                <option value="">All Cameras (<?= count($cameras) ?> configured)</option>
                <?php foreach ($cameras as $camera): ?>
                    <option value="<?= e($camera['camera_key']) ?>"><?= e($camera['name'] . ' · ' . $camera['area']) ?></option>
                <?php endforeach; ?>
            </select>
        </div>
        <div class="report-field">
            <label for="reportSeverity">SEVERITY</label>
            <select id="reportSeverity">
                <option value="">All Severities</option>
                <option value="critical">Critical (&ge; 40%)</option>
                <option value="high">High (&ge; 25%)</option>
                <option value="medium">Medium (&ge; 15%)</option>
                <option value="low">Low (&lt; 15%)</option>
            </select>
        </div>
        <div class="report-field">
            <label for="reportStatus">STATUS</label>
            <select id="reportStatus">
                <option value="">All Statuses</option>
                <option value="active">Active Waterlogging</option>
                <option value="cleared">Cleared</option>
            </select>
        </div>
        <div class="report-actions">
            <button type="button" class="secondary" id="btnTodayFlood">Today</button>
            <button type="button" class="primary" id="btnRefreshFlood"><i class="bi bi-search"></i> Apply</button>
        </div>
    </div>

    <!-- Live Monitoring Telemetry Bar -->
    <div class="report-message" id="floodModelStatus">
        <i class="bi bi-cpu"></i> WaterNet LinkNet-B4 AI Active · Round-robin monitoring across configured CCTV network · Automatic dual-photo capture enabled
    </div>
    
    <div class="d-flex flex-wrap align-items-center justify-content-between gap-3 px-3 py-2 my-2 rounded text-muted small" style="background: rgba(15, 23, 42, 0.6); border: 1px solid rgba(255, 255, 255, 0.08);">
        <div><i class="bi bi-diagram-3 me-1 text-info"></i><b>Network Capacity:</b> <span id="statConfigured">-</span> configured | <span id="statOnline" class="text-success">-</span> online | <span id="statMonitored" class="text-primary">-</span> scheduled</div>
        <div><i class="bi bi-stopwatch me-1 text-warning"></i><b>Inference Latency:</b> <span id="statInference">-</span> ms avg | <b>Full Cycle:</b> ~<span id="statCycleTime">-</span>s</div>
        <div><i class="bi bi-activity me-1 text-success"></i><b>Current Target:</b> <span id="statCurrentCam" class="font-monospace text-light">idle</span></div>
    </div>

    <p class="muted">Original CCTV evidence is shown first. AI outlines are estimates, not proof of flooding. Cameras without road ROI can save suspected-water alerts; coverage is full-frame, not road coverage. Historical alerts may use older detection rules.</p>
    <details style="margin:12px 0;padding:12px;border:1px solid #294054;border-radius:10px;">
        <summary style="cursor:pointer;font-weight:600">Live camera processing <span id="floodProgress">Loading...</span></summary>
        <p class="muted" id="floodLiveCounts">Waiting for camera telemetry</p>
        <div style="max-height:360px;overflow:auto"><table style="width:100%;border-collapse:collapse;text-align:left;font-size:.85rem"><thead><tr><th>Camera</th><th>Observation</th><th>Coverage</th><th>Score</th><th>Last checked</th></tr></thead><tbody id="floodLiveRows"></tbody></table></div>
    </details>
    <div class="report-message" id="floodStatus">Loading recent flood incident captures...</div>

    <!-- Captured Photo Gallery Grid -->
    <div class="violations-grid" id="floodGrid" style="margin-top: 20px;"></div>
</article>

<!-- Photo Preview Modal with Segmentation Toggle -->
<div class="camera-focus-modal" id="floodPhotoModal" style="display:none">
    <div class="camera-focus-shell" style="max-width:960px">
        <div class="camera-focus-head">
            <div class="camera-focus-title">
                <b id="floodModalTitle">WaterNet Road Flood Evidence</b>
                <span id="floodModalSubtitle">Incident Capture</span>
            </div>
            <div class="camera-focus-controls">
                <div class="btn-group btn-group-sm me-2" role="group">
                    <button type="button" class="btn btn-primary" id="btnViewAnnotated"><i class="bi bi-layers-fill me-1"></i> AI outline</button>
                    <button type="button" class="btn btn-outline-secondary" id="btnViewOriginal"><i class="bi bi-camera me-1"></i> Original CCTV</button>
                </div>
                <button type="button" id="btnOpenFloodPhoto" title="Open Image In New Tab"><i class="bi bi-box-arrow-up-right"></i> Open</button>
                <button type="button" id="btnCloseFloodModal" title="Close"><i class="bi bi-x-lg"></i></button>
            </div>
        </div>
        <div style="background:#02070c;text-align:center;padding:12px;position:relative">
            <img id="floodModalImg" src="" alt="Flood evidence" style="max-width:100%;max-height:75vh;border-radius:8px;object-fit:contain">
            <div id="floodModalHud" style="position:absolute; bottom:20px; left:20px; background:rgba(0,0,0,0.75); padding:8px 14px; border-radius:6px; font-size:0.85rem; color:#fff; text-align:left;">
                <span id="hudCoverage">Coverage: -</span> · <span id="hudConfidence">Prob: -</span> · <span id="hudDuration">Inference: - ms</span>
            </div>
        </div>
        <div class="camera-focus-foot">
            <span id="floodModalFooter">Captured by CivicVision WaterNet LinkNet-B4 AI Detection</span>
        </div>
    </div>
</div>

<link rel="stylesheet" href="assets/traffic_crowd.css?v=flood-1">
<?php render_page_end(['assets/flood.js?v=waternet-3']); ?>
