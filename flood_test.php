<?php
require_once __DIR__ . DIRECTORY_SEPARATOR . 'ui_common.php';
render_page_start('flood_test', 'Flood Detection – Live Test', 'Real-time CCTV frame acquisition and V-FloodNet WaterNet (LinkNet-B4) segmentation evaluation');
?>

<div class="row g-3 mb-4">
    <!-- Camera Selection and Controls -->
    <div class="col-12">
        <div class="ops-card p-4">
            <div class="d-flex flex-wrap align-items-center justify-content-between gap-3">
                <div class="d-flex align-items-center gap-3 flex-grow-1" style="max-width: 600px;">
                    <label for="cameraSelect" class="form-label fw-bold mb-0 text-nowrap"><i class="bi bi-camera-video me-1"></i>Select CCTV Camera:</label>
                    <select id="cameraSelect" class="form-select form-select-lg">
                        <option value="">Loading configured cameras...</option>
                    </select>
                </div>
                <div class="d-flex align-items-center gap-2">
                    <button id="btnStart" class="btn btn-primary px-4 py-2 fw-bold" disabled>
                        <i class="bi bi-play-circle me-1"></i> Start Detection
                    </button>
                    <button id="btnStop" class="btn btn-outline-danger px-4 py-2 fw-bold" disabled>
                        <i class="bi bi-stop-circle me-1"></i> Stop Detection
                    </button>
                </div>
            </div>

            <div class="mt-3 pt-3 border-top d-flex flex-wrap align-items-center gap-4 text-muted small">
                <div><b>Backend Feed API:</b> <span id="feedUrl" class="text-body font-monospace"><?= e($stream_base) ?></span></div>
                <div><b>Camera Feed Status:</b> <span id="camStatusBadge" class="badge bg-secondary">Unknown</span></div>
                <div><b>Flood Model:</b> <span id="modelStatusBadge" class="badge bg-secondary">Checking...</span></div>
                <div><b>Refresh Cadence:</b> <span class="badge bg-dark">Every 3.0s</span></div>
            </div>
        </div>
    </div>
</div>

<!-- Detection Telemetry Header -->
<div class="row g-3 mb-4">
    <div class="col-md-3">
        <div class="ops-card p-3 text-center">
            <div class="text-muted small fw-bold text-uppercase">Detection Status</div>
            <div id="statStatus" class="fs-5 fw-bold text-secondary mt-1">Waiting for camera</div>
        </div>
    </div>
    <div class="col-md-3">
        <div class="ops-card p-3 text-center">
            <div class="text-muted small fw-bold text-uppercase">Water Coverage</div>
            <div id="statCoverage" class="fs-4 fw-bold text-info mt-1">0.0%</div>
            <small id="statCoverageDetail" class="text-muted">0 / 0 px in ROI</small>
        </div>
    </div>
    <div class="col-md-3">
        <div class="ops-card p-3 text-center">
            <div class="text-muted small fw-bold text-uppercase">Model Confidence</div>
            <div id="statConfidence" class="fs-4 fw-bold text-warning mt-1">0.00</div>
            <small id="statClass" class="text-muted">Class: none</small>
        </div>
    </div>
    <div class="col-md-3">
        <div class="ops-card p-3 text-center">
            <div class="text-muted small fw-bold text-uppercase">Inference Speed</div>
            <div id="statInference" class="fs-4 fw-bold text-success mt-1">0 ms</div>
            <small id="statTimestamp" class="text-muted">Timestamp: --:--:--</small>
        </div>
    </div>
</div>

<!-- Live Visual Output Panels -->
<div class="row g-3 mb-4">
    <!-- Panel 1: Original CCTV Frame -->
    <div class="col-lg-6">
        <div class="ops-card p-3">
            <div class="d-flex align-items-center justify-content-between mb-2">
                <h6 class="mb-0 fw-bold"><i class="bi bi-camera me-1"></i> Original CCTV Frame</h6>
                <span id="origFrameBadge" class="badge bg-secondary">Waiting</span>
            </div>
            <div class="position-relative bg-black rounded overflow-hidden d-flex align-items-center justify-content-center" style="min-height: 380px;">
                <img id="imgOriginal" class="img-fluid w-100" style="display: none; max-height: 520px; object-fit: contain;" alt="Original CCTV Stream">
                <div id="placeholderOrig" class="text-center text-muted p-4">
                    <i class="bi bi-camera-video-off fs-1 d-block mb-2"></i>
                    <span>Select a camera and click <b>Start Detection</b> to capture live frame</span>
                </div>
            </div>
        </div>
    </div>

    <!-- Panel 2: WaterNet Flood Prediction -->
    <div class="col-lg-6">
        <div class="ops-card p-3">
            <div class="d-flex align-items-center justify-content-between mb-2">
                <h6 class="mb-0 fw-bold"><i class="bi bi-bounding-box me-1"></i> WaterNet Flood Prediction (LinkNet-B4)</h6>
                <span id="predFrameBadge" class="badge bg-secondary">Waiting</span>
            </div>
            <div class="position-relative bg-black rounded overflow-hidden d-flex align-items-center justify-content-center" style="min-height: 380px;">
                <img id="imgAnnotated" class="img-fluid w-100" style="display: none; max-height: 520px; object-fit: contain;" alt="WaterNet Flood Prediction">
                <div id="placeholderAnnot" class="text-center text-muted p-4">
                    <i class="bi bi-water fs-1 d-block mb-2 text-info"></i>
                    <span>Segmentation boundary and waterlogging telemetry will appear here</span>
                </div>
            </div>
        </div>
    </div>
</div>

<!-- Live Diagnostics & Testing Log -->
<div class="row g-3">
    <div class="col-12">
        <div class="ops-card p-3">
            <h6 class="fw-bold mb-2"><i class="bi bi-info-circle me-1"></i> Camera & Model Diagnostics</h6>
            <div class="table-responsive">
                <table class="table table-sm table-bordered mb-0 small">
                    <tbody>
                        <tr>
                            <th class="w-25 bg-light">Selected Camera</th>
                            <td id="diagCamKey">-</td>
                            <th class="w-25 bg-light">Area / Location</th>
                            <td id="diagCamArea">-</td>
                        </tr>
                        <tr>
                            <th class="bg-light">Road Region of Interest (ROI)</th>
                            <td id="diagRoi">-</td>
                            <th class="bg-light">Last Processed Time</th>
                            <td id="diagLastProc">-</td>
                        </tr>
                        <tr>
                            <th class="bg-light">Evidence Snapshot</th>
                            <td id="diagEvidence" colspan="3"><span class="text-muted">Cooldown active (30s) or no water detected</span></td>
                        </tr>
                    </tbody>
                </table>
            </div>
        </div>
    </div>
</div>

<script>
(() => {
    const streamBase = <?= json_encode($stream_base) ?>;
    const cameraSelect = document.getElementById('cameraSelect');
    const btnStart = document.getElementById('btnStart');
    const btnStop = document.getElementById('btnStop');

    const camStatusBadge = document.getElementById('camStatusBadge');
    const modelStatusBadge = document.getElementById('modelStatusBadge');

    const statStatus = document.getElementById('statStatus');
    const statCoverage = document.getElementById('statCoverage');
    const statCoverageDetail = document.getElementById('statCoverageDetail');
    const statConfidence = document.getElementById('statConfidence');
    const statClass = document.getElementById('statClass');
    const statInference = document.getElementById('statInference');
    const statTimestamp = document.getElementById('statTimestamp');

    const imgOriginal = document.getElementById('imgOriginal');
    const imgAnnotated = document.getElementById('imgAnnotated');
    const placeholderOrig = document.getElementById('placeholderOrig');
    const placeholderAnnot = document.getElementById('placeholderAnnot');
    const origFrameBadge = document.getElementById('origFrameBadge');
    const predFrameBadge = document.getElementById('predFrameBadge');

    const diagCamKey = document.getElementById('diagCamKey');
    const diagCamArea = document.getElementById('diagCamArea');
    const diagRoi = document.getElementById('diagRoi');
    const diagLastProc = document.getElementById('diagLastProc');
    const diagEvidence = document.getElementById('diagEvidence');

    let isRunning = false;
    let pollTimer = null;
    let currentCameraKey = '';
    let camerasData = [];

    // Load available cameras from backend
    async function loadCameras() {
        try {
            const resp = await fetch(`${streamBase}/analytics/flood_test/cameras`);
            const data = await resp.json();
            if (!data.ok) throw new Error(data.error || 'Failed to load cameras');

            camerasData = data.cameras || [];
            modelStatusBadge.textContent = data.flood_model_status === 'loaded' ? 'Loaded (YOLOv8n-seg)' : 'Unavailable';
            modelStatusBadge.className = `badge bg-${data.flood_model_status === 'loaded' ? 'success' : 'danger'}`;

            cameraSelect.innerHTML = '<option value="">-- Choose Camera Channel --</option>';
            camerasData.forEach(cam => {
                const opt = document.createElement('option');
                opt.value = cam.camera_key;
                const ch = cam.channel_no ? `Ch ${cam.channel_no}` : '';
                opt.textContent = `${cam.camera_name} [${ch}] - ${cam.area_name || cam.camera_ip}`;
                cameraSelect.appendChild(opt);
            });

            if (data.active_test_camera) {
                cameraSelect.value = data.active_test_camera;
                onCameraSelected();
            }
        } catch (err) {
            console.error('Error loading cameras:', err);
            cameraSelect.innerHTML = '<option value="">Failed to load camera configuration from backend</option>';
            modelStatusBadge.textContent = 'Error connecting to Flask';
            modelStatusBadge.className = 'badge bg-danger';
        }
    }

    function onCameraSelected() {
        currentCameraKey = cameraSelect.value;
        const cam = camerasData.find(c => c.camera_key === currentCameraKey);
        if (cam) {
            btnStart.disabled = false;
            diagCamKey.textContent = `${cam.camera_name} (${cam.camera_key})`;
            diagCamArea.textContent = cam.area_name || '-';
            camStatusBadge.textContent = cam.connected ? 'Online' : 'Standby / Connecting';
            camStatusBadge.className = `badge bg-${cam.connected ? 'success' : 'warning text-dark'}`;
        } else {
            btnStart.disabled = true;
            btnStop.disabled = true;
            diagCamKey.textContent = '-';
            diagCamArea.textContent = '-';
        }
    }

    cameraSelect.addEventListener('change', onCameraSelected);

    // Start detection
    btnStart.addEventListener('click', async () => {
        if (!currentCameraKey) return;
        btnStart.disabled = true;
        btnStop.disabled = false;
        cameraSelect.disabled = true;
        isRunning = true;

        statStatus.textContent = 'Starting...';
        statStatus.className = 'fs-5 fw-bold text-warning';

        try {
            await fetch(`${streamBase}/analytics/flood_test/start`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ camera_key: currentCameraKey })
            });
        } catch (e) {
            console.warn('Start trigger warning:', e);
        }

        // Run immediate poll then loop
        pollFrame();
        pollTimer = setInterval(pollFrame, 3000);
    });

    // Stop detection
    btnStop.addEventListener('click', async () => {
        isRunning = false;
        if (pollTimer) clearInterval(pollTimer);
        btnStart.disabled = false;
        btnStop.disabled = true;
        cameraSelect.disabled = false;

        statStatus.textContent = 'Stopped';
        statStatus.className = 'fs-5 fw-bold text-secondary';
        origFrameBadge.textContent = 'Paused';
        predFrameBadge.textContent = 'Paused';

        try {
            await fetch(`${streamBase}/analytics/flood_test/stop`, { method: 'POST' });
        } catch (e) {
            console.warn('Stop trigger error:', e);
        }
    });

    // Poll latest frame
    async function pollFrame() {
        if (!isRunning || !currentCameraKey) return;

        try {
            const resp = await fetch(`${streamBase}/analytics/flood_test/frame?camera_key=${encodeURIComponent(currentCameraKey)}`);
            const data = await resp.json();

            if (!data.ok) {
                statStatus.textContent = data.status || 'Processing error';
                statStatus.className = 'fs-5 fw-bold text-danger';
                return;
            }

            // Update status & badges
            statStatus.textContent = data.status || 'Active';
            if (data.status === 'Potential waterlogging detected') {
                statStatus.className = 'fs-5 fw-bold text-danger';
            } else if (data.status === 'Minor surface water / reflection') {
                statStatus.className = 'fs-5 fw-bold text-warning';
            } else {
                statStatus.className = 'fs-5 fw-bold text-success';
            }

            camStatusBadge.textContent = data.connected ? 'Online' : 'Waiting for frame';
            camStatusBadge.className = `badge bg-${data.connected ? 'success' : 'warning text-dark'}`;

            statCoverage.textContent = `${(data.water_coverage_pct || 0).toFixed(1)}%`;
            statCoverageDetail.textContent = `${data.water_pixels || 0} / ${data.total_roi_pixels || 0} px in ROI`;

            statConfidence.textContent = (data.confidence || 0).toFixed(2);
            statClass.textContent = `Class: ${data.predicted_class || 'none'}`;

            statInference.textContent = `${data.inference_duration_ms || 0} ms`;
            statTimestamp.textContent = `Captured: ${data.frame_timestamp || '--'}`;

            diagRoi.textContent = data.has_roi ? 'Active Road ROI Polygon' : 'Full-frame screening (suspected alerts allowed)';
            diagRoi.className = data.has_roi ? 'text-success fw-bold' : 'text-warning';
            diagLastProc.textContent = data.processed_at || '-';

            if (data.saved_evidence_path) {
                diagEvidence.innerHTML = `<span class="badge bg-info text-dark">Saved: ${data.saved_evidence_path}</span>`;
            }

            // Update original image
            if (data.orig_image_b64) {
                imgOriginal.src = `data:image/jpeg;base64,${data.orig_image_b64}`;
                imgOriginal.style.display = 'block';
                placeholderOrig.style.display = 'none';
                origFrameBadge.textContent = 'Live Frame';
                origFrameBadge.className = 'badge bg-success';
            }

            // Update annotated image
            if (data.annot_image_b64) {
                imgAnnotated.src = `data:image/jpeg;base64,${data.annot_image_b64}`;
                imgAnnotated.style.display = 'block';
                placeholderAnnot.style.display = 'none';
                predFrameBadge.textContent = 'YOLOv8 Segmentation';
                predFrameBadge.className = 'badge bg-primary';
            }

        } catch (err) {
            console.error('Frame poll error:', err);
            statStatus.textContent = 'Camera offline / Connection timeout';
            statStatus.className = 'fs-5 fw-bold text-danger';
        }
    }

    // Initialize
    loadCameras();
})();
</script>

<?php
render_page_end();
?>
