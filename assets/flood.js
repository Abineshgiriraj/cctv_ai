(() => {
    const q = (s, r = document) => r.querySelector(s);
    const qa = (s, r = document) => Array.from(r.querySelectorAll(s));
    const esc = (t) => {
        if (!t) return '';
        const div = document.createElement('div');
        div.textContent = t;
        return div.innerHTML;
    };

    const cfg = window.CCTV_UI_CONFIG || {};
    const baseUrl = (cfg.baseUrl || 'http://127.0.0.1:5000').replace(/\/+$/, '');
    const cameras = Array.isArray(cfg.cameras) ? cfg.cameras : [];

    let currentEvents = [];
    let selectedEvent = null;
    let showingAnnotated = false;
    let refreshTimer = null;

    function getImageUrl(path, eventId, isAnnotated = true) {
        if (path) {
            let clean = String(path).replace(/\\/g, '/');
            if (clean.includes('data/flood_evidence')) {
                clean = clean.substring(clean.indexOf('data/flood_evidence'));
            } else if (clean.startsWith('flood_evidence/')) {
                clean = 'data/' + clean;
            }
            return encodeURI(clean) + '?t=' + Date.now();
        }
        const typeStr = isAnnotated ? 'annotated' : 'original';
        return `${baseUrl}/analytics/flood_image/${eventId}?type=${typeStr}&t=${Date.now()}`;
    }

    let statusBusy = false;
    async function checkMonitoringStatus() {
        if (statusBusy) return;
        statusBusy = true;
        try {
            const res = await fetch(`${baseUrl}/analytics/flood_status`, { cache: 'no-store' });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            if (res.ok) {
                const payload = await res.json();
                const data = payload.telemetry || {};
                renderCameraProgress(payload.cameras || {}, data);
                
                // KPIs
                if (q('#kpiTotalEvents')) q('#kpiTotalEvents').textContent = data.total_flood_events || 0;
                if (q('#kpiActiveEvents')) q('#kpiActiveEvents').textContent = data.active_flood_events || 0;
                if (q('#kpiCamerasMonitored')) q('#kpiCamerasMonitored').textContent = data.monitored_cameras || 0;
                if (q('#kpiCamerasSub')) {
                    q('#kpiCamerasSub').textContent = `${data.online_cameras || 0} online / ${data.total_configured || cameras.length} configured`;
                }

                // Telemetry bar
                if (q('#statConfigured')) q('#statConfigured').textContent = data.total_configured || cameras.length;
                if (q('#statOnline')) q('#statOnline').textContent = data.online_cameras || 0;
                if (q('#statMonitored')) q('#statMonitored').textContent = data.monitored_cameras || 0;
                if (q('#statInference')) q('#statInference').textContent = data.avg_inference_ms || 0;
                if (q('#statCycleTime')) q('#statCycleTime').textContent = data.estimated_full_cycle_seconds || (data.last_cycle_duration_seconds || 0);
                if (q('#statCurrentCam')) {
                    q('#statCurrentCam').textContent = data.currently_processing_key || 'idle';
                }

                const modelEl = q('#floodModelStatus');
                if (modelEl) {
                    const active = data.enabled && data.model_loaded;
                    modelEl.className = active ? "report-message success" : "report-message error";
                    modelEl.textContent = `${active ? "WaterNet monitoring" : "WaterNet inactive / unavailable"} · ${data.monitored_cameras || 0} scheduled · ${data.roi_configured_cameras || 0} cameras with ROI · ${data.active_flood_events || 0} AI alerts · verify original evidence`;
                }
            }
        } catch (err) {
            const el = q("#floodModelStatus");
            if (el) { el.className = "report-message error"; el.textContent = "Monitoring status unavailable"; }
            console.warn('Could not fetch flood summary:', err);
        } finally { statusBusy = false; }
    }

    function renderCameraProgress(states, telemetry) {
        const rows = Object.entries(states);
        const checked = rows.filter(([, s]) => s.online && s.last_processed_at).length;
        const inferred = rows.filter(([, s]) => s.online && s.last_inference_at).length;
        const poor = rows.filter(([, s]) => s.online && s.observation_status === "poor_visibility").length;
        const suspected = rows.filter(([, s]) => s.online && /suspected|roi_water|roi_alert/.test(s.observation_status || "")).length;
        if (q("#floodProgress")) q("#floodProgress").textContent = `${checked}/${telemetry.online_cameras || 0} online checked since startup`;
        if (q("#floodLiveCounts")) q("#floodLiveCounts").textContent = `${inferred} online cameras with inference · ${poor} poor visibility · ${suspected} positive predictions · ${rows.filter(([, s]) => !s.online).length} offline`;
        const body = q("#floodLiveRows");
        if (!body) return;
        const labels = {waiting:"Waiting",offline:"Offline",disabled:"Disabled",poor_visibility:"Poor visibility",waiting_for_fresh_frame:"Waiting for fresh frame",no_significant_water:"No significant water",possible_surface_water:"Possible surface water",suspected_waterlogging:"Suspected water",roi_water_prediction:"Road ROI water prediction",suspected_alert_review:"Suspected alert - review",roi_alert_review:"ROI alert - review",processing_error:"Processing error"};
        body.innerHTML = rows.map(([key,s]) => `<tr><td>${esc(s.camera_name || key)}</td><td>${esc(labels[s.observation_status] || "Waiting")}</td><td>${s.last_coverage == null || !s.last_inference_at || !s.online ? "—" : Number(s.last_coverage).toFixed(1) + "%"}</td><td>${s.last_prob == null || !s.last_inference_at || !s.online ? "—" : Number(s.last_prob).toFixed(2)}</td><td>${s.last_processed_at ? new Date(s.last_processed_at * 1000).toLocaleTimeString() : "—"}</td></tr>`).join("");
    }

    async function fetchFloodCaptures() {
        const grid = q('#floodGrid');
        const statusEl = q('#floodStatus');
        if (!grid) return;

        try {
            const fromDate = q('#reportFromDate')?.value || '';
            const toDate = q('#reportToDate')?.value || '';
            const fromTime = q('#reportFromTime')?.value || '';
            const toTime = q('#reportToTime')?.value || '';
            const cameraKey = q('#reportCamera')?.value || '';
            const severity = q('#reportSeverity')?.value || '';
            const status = q('#reportStatus')?.value || '';

            const params = new URLSearchParams({
                limit: 150,
                t: Date.now()
            });
            if (fromDate) params.set('from_date', fromDate);
            if (toDate) params.set('to_date', toDate);
            if (fromTime) params.set('from_time', fromTime);
            if (toTime) params.set('to_time', toTime);
            if (cameraKey) params.set('camera_key', cameraKey);
            if (severity) params.set('severity', severity);
            if (status) params.set('status', status);

            if (statusEl) {
                statusEl.classList.remove('error');
                statusEl.textContent = 'Loading flood incident captures...';
            }

            const res = await fetch(`${baseUrl}/analytics/flood_report?${params.toString()}`, { cache: 'no-store' });
            if (!res.ok) {
                throw new Error(`Server returned HTTP ${res.status}`);
            }
            const data = await res.json();
            if (!data.ok) {
                throw new Error(data.error || 'Failed to query flood events');
            }

            const rows = data.events || [];
            currentEvents = rows;

            if (q('#kpiTotalPhotos')) q('#kpiTotalPhotos').textContent = rows.length;

            if (rows.length === 0) {
                if (statusEl) statusEl.textContent = 'No flood incident photos captured for the selected criteria.';
                grid.innerHTML = `
                    <div style="grid-column: 1 / -1; text-align: center; padding: 48px 16px; color: var(--ops-muted, #94a3b8); border: 1px dashed var(--ops-border, #1f2e3d); border-radius: 12px; background: rgba(8, 19, 31, 0.4);">
                        <i class="bi bi-water" style="font-size: 2.2rem; display: block; margin-bottom: 8px; color: #38bdf8; opacity: 0.7;"></i>
                        <b style="color: #cbd5e1; font-size: 1rem;">No Flood Evidence Photos Found</b>
                        <p style="margin-top: 6px; font-size: 0.85rem;">When waterlogging is confirmed by WaterNet LinkNet-B4 AI across monitored cameras, evidence snapshots will appear here automatically.</p>
                    </div>
                `;
                return;
            }

            if (statusEl) statusEl.textContent = `Showing ${rows.length} AI flood alert ${rows.length === 1 ? 'record' : 'records'}`;

            grid.innerHTML = rows.map((ev, idx) => {
                const key = ev.camera_key;
                const cam = cameras.find(c => c.camera_key === key);
                const camName = cam?.name || ev.camera_name || key || 'CCTV Camera';
                const camArea = cam?.area || ev.area || 'Monitored Road';

                let sevClass = 'primary';
                if (ev.severity === 'critical') sevClass = 'danger';
                else if (ev.severity === 'high') sevClass = 'warning';
                else if (ev.severity === 'medium') sevClass = 'info';

                const isActive = (ev.status === 'active');
                const scopeLabel = ev.detection_scope === "road_roi" ? "Road ROI AI alert" : ev.detection_scope === "full_frame" ? "Suspected water (full frame)" : "Historical AI alert";
                const statusBadge = isActive 
                    ? '<span class="badge bg-danger text-uppercase"><i class="bi bi-water me-1"></i>AI alert - review</span>'
                    : '<span class="badge bg-success text-uppercase"><i class="bi bi-check-circle me-1"></i>Cleared</span>';

                // Preserve original evidence as the default card preview
                const photoUrl = getImageUrl(ev.evidence_image, ev.id, false);
                const fallbackUrl = `${baseUrl}/analytics/flood_image/${ev.id}?type=original`;

                return `
                <article class="violation-card photo-clickable" data-idx="${idx}">
                    <div class="violation-image">
                        <img src="${photoUrl}" loading="lazy" alt="WaterNet evidence" onerror="this.onerror=null; this.src='${fallbackUrl}';">
                        <span class="badge bg-dark position-absolute top-0 start-0 m-2 px-2 py-1 shadow" style="font-size:0.75rem; background:rgba(15,23,42,0.85)!important;">
                            ${ev.water_coverage_pct.toFixed(1)}% predicted coverage
                        </span>
                    </div>
                    <div class="violation-body">
                        <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
                            <b title="${esc(camName)}">${esc(camName)}</b>
                            <span class="chip ${sevClass}">${esc(ev.severity.toUpperCase())}</span>
                        </div>
                        <p class="muted" style="margin:2px 0 6px; font-size:0.82rem;"><i class="bi bi-geo-alt me-1"></i>${esc(camArea)}</p>
                        <p style="font-size:.8rem;color:#fbbf24">${esc(scopeLabel)} · ${Number(ev.water_coverage_pct).toFixed(1)}% predicted coverage · score ${Number(ev.confidence).toFixed(2)}</p>
                        <div style="display:flex; justify-content:space-between; align-items:center; font-size:0.8rem; border-top:1px solid rgba(255,255,255,0.06); padding-top:6px; margin-top:4px;">
                            <span class="text-muted"><i class="bi bi-clock me-1"></i>${esc(ev.started_at || '')}</span>
                            ${statusBadge}
                        </div>
                    </div>
                </article>
                `;
            }).join('');

            // Attach click handler for modal
            qa('.photo-clickable', grid).forEach(card => {
                card.addEventListener('click', () => {
                    const idx = parseInt(card.getAttribute('data-idx'), 10);
                    if (!isNaN(idx) && currentEvents[idx]) {
                        openFloodModal(currentEvents[idx]);
                    }
                });
            });

        } catch (err) {
            console.error('Fetch error:', err);
            if (statusEl) {
                statusEl.classList.add('error');
                statusEl.textContent = 'Error loading flood captures: ' + err.message;
            }
        }
    }

    function openFloodModal(ev) {
        selectedEvent = ev;
        showingAnnotated = false;

        const modal = q('#floodPhotoModal');
        const modalImg = q('#floodModalImg');
        const titleEl = q('#floodModalTitle');
        const subtitleEl = q('#floodModalSubtitle');
        const btnAnnot = q('#btnViewAnnotated');
        const btnOrig = q('#btnViewOriginal');

        if (!modal || !modalImg) return;

        titleEl.textContent = `${ev.camera_name || ev.camera_key} · Flood Evidence`;
        subtitleEl.textContent = `Predicted coverage: ${ev.water_coverage_pct.toFixed(1)}% | Detected: ${ev.started_at}`;

        // HUD telemetry
        if (q('#hudCoverage')) q('#hudCoverage').textContent = `Coverage: ${ev.water_coverage_pct.toFixed(1)}%`;
        if (q('#hudConfidence')) q('#hudConfidence').textContent = `Model score: ${ev.confidence.toFixed(2)}`;
        if (q('#hudDuration')) q('#hudDuration').textContent = `Inference: ${ev.inference_duration_ms.toFixed(0)} ms`;

        btnOrig.className = "btn btn-primary";
        btnAnnot.className = "btn btn-outline-secondary";
        updateModalImage();

        btnAnnot.onclick = () => {
            showingAnnotated = true;
            btnAnnot.className = 'btn btn-primary';
            btnOrig.className = 'btn btn-outline-secondary';
            updateModalImage();
        };

        btnOrig.onclick = () => {
            showingAnnotated = false;
            btnOrig.className = 'btn btn-primary';
            btnAnnot.className = 'btn btn-outline-secondary';
            updateModalImage();
        };

        q('#btnOpenFloodPhoto').onclick = () => {
            const url = showingAnnotated 
                ? getImageUrl(selectedEvent.annotated_image, selectedEvent.id, true)
                : getImageUrl(selectedEvent.evidence_image, selectedEvent.id, false);
            window.open(url, '_blank');
        };

        modal.style.display = 'flex';
    }

    function updateModalImage() {
        if (!selectedEvent) return;
        const modalImg = q('#floodModalImg');
        if (showingAnnotated) {
            modalImg.src = getImageUrl(selectedEvent.annotated_image || selectedEvent.evidence_image, selectedEvent.id, true);
        } else {
            modalImg.src = getImageUrl(selectedEvent.evidence_image, selectedEvent.id, false);
        }
    }

    function closeFloodModal() {
        const modal = q('#floodPhotoModal');
        if (modal) modal.style.display = 'none';
        selectedEvent = null;
    }

    // Event listeners
    q('#btnCloseFloodModal')?.addEventListener('click', closeFloodModal);
    q('#floodPhotoModal')?.addEventListener('click', (e) => {
        if (e.target.id === 'floodPhotoModal') closeFloodModal();
    });

    q('#btnRefreshFlood')?.addEventListener('click', () => {
        fetchFloodCaptures();
        checkMonitoringStatus();
    });

    q('#btnTodayFlood')?.addEventListener('click', () => {
        const today = new Date().toISOString().split('T')[0];
        if (q('#reportFromDate')) q('#reportFromDate').value = today;
        if (q('#reportToDate')) q('#reportToDate').value = today;
        if (q('#reportFromTime')) q('#reportFromTime').value = '00:00';
        if (q('#reportToTime')) q('#reportToTime').value = '23:59';
        fetchFloodCaptures();
    });

    // Auto-refresh every 8 seconds
    function startAutoRefresh() {
        if (refreshTimer) clearInterval(refreshTimer);
        refreshTimer = setInterval(() => {
            checkMonitoringStatus();
            // Refresh captures if modal not currently open
            if (q('#floodPhotoModal')?.style.display !== 'flex') {
                fetchFloodCaptures();
            }
        }, 8000);
    }

    // Initial load
    checkMonitoringStatus();
    fetchFloodCaptures();
    startAutoRefresh();
})();
