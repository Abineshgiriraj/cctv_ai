<?php
require __DIR__ . '/ui_common.php';
$today = date('Y-m-d');
render_page_start('crowd', 'Crowd Detection', 'Captured crowd gatherings, density surges, and overcrowding incidents with photographic evidence.');
?>

<!-- KPI Metrics Overview -->
<div class="operator-summary road-summary">
    <article class="operator-kpi">
        <span class="kpi-icon" style="color:#f87171;background:rgba(248,113,113,0.12)"><i class="bi bi-exclamation-triangle-fill"></i></span>
        <div>
            <small>OVERCROWDING EVENTS</small>
            <strong id="kpiCrowdCritical">0</strong>
            <p>Severe density surges</p>
        </div>
    </article>
    <article class="operator-kpi">
        <span class="kpi-icon" style="color:#fbbf24;background:rgba(251,191,36,0.12)"><i class="bi bi-people-fill"></i></span>
        <div>
            <small>HIGH DENSITY EVENTS</small>
            <strong id="kpiCrowdHigh">0</strong>
            <p>Elevated pedestrian presence</p>
        </div>
    </article>
    <article class="operator-kpi">
        <span class="kpi-icon" style="color:#38bdf8;background:rgba(56,189,248,0.12)"><i class="bi bi-camera-video"></i></span>
        <div>
            <small>ACTIVE CAMERAS</small>
            <strong id="kpiCrowdCameras">0</strong>
            <p>With logged incidents</p>
        </div>
    </article>
    <article class="operator-kpi">
        <span class="kpi-icon" style="color:#34d399;background:rgba(52,211,153,0.12)"><i class="bi bi-images"></i></span>
        <div>
            <small>CAPTURED PHOTOS</small>
            <strong id="kpiCrowdPhotos">0</strong>
            <p>Evidence captures</p>
        </div>
    </article>
</div>

<!-- Search & Filter Controls (Identical to Helmet Violations) -->
<article class="report-panel" id="crowd">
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
            <label for="reportSeverity">SEVERITY / LEVEL</label>
            <select id="reportSeverity">
                <option value="">All Density Levels</option>
                <option value="critical">Critical Overcrowding</option>
                <option value="warning">High Density</option>
                <option value="moderate">Moderate Crowd</option>
            </select>
        </div>
        <div class="report-actions">
            <button type="button" class="secondary" id="btnTodayCrowd">Today</button>
            <button type="button" class="primary" id="btnRefreshCrowd"><i class="bi bi-search"></i> Apply</button>
        </div>
    </div>

    <div class="report-message" id="crowdModelStatus"><i class="bi bi-cpu"></i> Crowd detector active · Automatic photo capture enabled across CCTV feeds</div>
    <div class="report-message" id="crowdStatus">Loading recent crowd captures...</div>

    <!-- Captured Photo Gallery Grid -->
    <div class="violations-grid" id="crowdGrid" style="margin-top: 20px;"></div>
</article>

<!-- Photo Preview Modal -->
<div class="camera-focus-modal" id="crowdPhotoModal" style="display:none">
    <div class="camera-focus-shell" style="max-width:920px">
        <div class="camera-focus-head">
            <div class="camera-focus-title">
                <b id="photoModalTitle">Crowd Photo Evidence</b>
                <span id="photoModalSubtitle">Incident Capture</span>
            </div>
            <div class="camera-focus-controls">
                <button type="button" id="btnOpenPhoto" title="Open Image In New Tab"><i class="bi bi-box-arrow-up-right"></i> Open</button>
                <button type="button" id="btnClosePhotoModal" title="Close"><i class="bi bi-x-lg"></i></button>
            </div>
        </div>
        <div style="background:#02070c;text-align:center;padding:12px">
            <img id="photoModalImg" src="" alt="Crowd evidence" style="max-width:100%;max-height:75vh;border-radius:8px;object-fit:contain">
        </div>
        <div class="camera-focus-foot">
            <span id="photoModalFooter">Captured by CivicVision CCTV AI Detection</span>
        </div>
    </div>
</div>

<link rel="stylesheet" href="assets/traffic_crowd.css?v=photo-2">
<?php render_page_end(['assets/crowd.js?v=fix-4']); ?>
