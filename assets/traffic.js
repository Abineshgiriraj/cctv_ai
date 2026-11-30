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
    let refreshTimer = null;

    function getEvidenceUrl(path, id) {
        if (path) {
            let clean = String(path).replace(/\\/g, '/');
            if (clean.includes('data/evidence')) {
                clean = clean.substring(clean.indexOf('data/evidence'));
            } else if (clean.startsWith('evidence/')) {
                clean = 'data/' + clean;
            }
            return encodeURI(clean) + '?t=' + Date.now();
        }
        return `${baseUrl}/analytics/traffic_event_image/${id}?t=${Date.now()}`;
    }

    async function checkModelStatus() {
        const el = q('#trafficModelStatus');
        if (!el) return;
        try {
            const res = await fetch(`${baseUrl}/analytics/traffic_summary`, { cache: 'no-store' });
            if (res.ok) {
                const data = await res.json();
                el.className = 'report-message success';
                el.innerHTML = `<i class="bi bi-check-circle-fill"></i> Traffic detector active · Monitoring ${data.total_cameras || cameras.length} CCTV cameras · ${data.active_alerts || 0} active congestion/queue events`;
            } else {
                el.className = 'report-message';
                el.innerHTML = `<i class="bi bi-info-circle"></i> Traffic detector service standing by (${res.status})`;
            }
        } catch (err) {
            el.className = 'report-message';
            el.innerHTML = `<i class="bi bi-info-circle"></i> Traffic detector operating in local background mode`;
        }
    }

    async function fetchTrafficCaptures() {
        const grid = q('#trafficGrid');
        const statusEl = q('#trafficStatus');
        if (!grid) return;

        try {
            const fromDate = q('#reportFromDate')?.value || '';
            const toDate = q('#reportToDate')?.value || '';
            const fromTime = q('#reportFromTime')?.value || '';
            const toTime = q('#reportToTime')?.value || '';
            const cameraKey = q('#reportCamera')?.value || '';
            const eventType = q('#reportEventType')?.value || '';

            const params = new URLSearchParams({
                limit: 150,
                t: Date.now()
            });
            if (fromDate) params.set('from_date', fromDate);
            if (toDate) params.set('to_date', toDate);
            if (fromTime) params.set('from_time', fromTime);
            if (toTime) params.set('to_time', toTime);
            if (cameraKey) params.set('camera_key', cameraKey);
            if (eventType) params.set('event_type', eventType);

            if (statusEl) {
                statusEl.classList.remove('error');
                statusEl.textContent = 'Loading traffic captures...';
            }

            const res = await fetch(`${baseUrl}/analytics/traffic_report?${params.toString()}`, { cache: 'no-store' });
            if (!res.ok) {
                throw new Error(`Server returned HTTP ${res.status}`);
            }
            const data = await res.json();
            if (!data.ok) {
                throw new Error(data.error || 'Failed to query traffic events');
            }

            const rows = data.events || [];
            currentEvents = rows;

            // Update KPIs
            let congestionCount = 0;
            let queueCount = 0;
            const uniqueCams = new Set();

            rows.forEach(r => {
                if (r.event_type === 'congestion') congestionCount++;
                if (r.event_type === 'queue') queueCount++;
                if (r.camera_key) uniqueCams.add(r.camera_key);
            });

            if (q('#kpiCongestionCount')) q('#kpiCongestionCount').textContent = congestionCount;
            if (q('#kpiQueueCount')) q('#kpiQueueCount').textContent = queueCount;
            if (q('#kpiCamerasWithEvents')) q('#kpiCamerasWithEvents').textContent = uniqueCams.size;
            if (q('#kpiTotalPhotos')) q('#kpiTotalPhotos').textContent = rows.length;

            if (rows.length === 0) {
                if (statusEl) statusEl.textContent = 'No traffic incident photos captured for the selected criteria.';
                grid.innerHTML = `
                    <div style="grid-column: 1 / -1; text-align: center; padding: 48px 16px; color: var(--ops-muted, #94a3b8); border: 1px dashed var(--ops-border, #1f2e3d); border-radius: 12px; background: rgba(8, 19, 31, 0.4);">
                        <i class="bi bi-camera" style="font-size: 2.2rem; display: block; margin-bottom: 8px; opacity: 0.6;"></i>
                        <b style="color: #cbd5e1; font-size: 1rem;">No Traffic Evidence Photos Found</b>
                        <p style="margin-top: 6px; font-size: 0.85rem;">When congestion or vehicle queues persist across monitored cameras, evidence snapshots will appear here automatically.</p>
                    </div>
                `;
                return;
            }

            if (statusEl) statusEl.textContent = `Showing ${rows.length} captured traffic incident ${rows.length === 1 ? 'photo' : 'photos'}`;

            grid.innerHTML = rows.map((ev, idx) => {
                const key = ev.camera_key;
                const cam = cameras.find(c => c.camera_key === key);
                const camName = cam?.name || key || 'CCTV Camera';
                const camArea = cam?.area || 'Monitored Junction';
                const isCongestion = (ev.event_type === 'congestion');

                const chipClass = isCongestion ? 'danger' : 'warning';
                const chipLabel = isCongestion ? 'CONGESTION' : 'VEHICLE QUEUE';
                const photoUrl = getEvidenceUrl(ev.evidence_image, ev.id);
                const fallbackUrl = `${baseUrl}/analytics/traffic_event_image/${ev.id}`;

                return `
                <article class="violation-card photo-clickable" data-idx="${idx}">
                    <div class="violation-image">
                        <img src="${photoUrl}" loading="lazy" alt="Traffic photo evidence" onerror="this.onerror=null; this.src='${fallbackUrl}';">
                    </div>
                    <div class="violation-body">
                        <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
                            <b title="${esc(camName)}">${esc(camName)}</b>
                            <span class="status-chip ${chipClass}">${chipLabel}</span>
                        </div>
                        <div class="violation-meta">
                            <span><i class="bi bi-geo-alt"></i> ${esc(camArea)}</span>
                            <span><i class="bi bi-clock"></i> ${esc(ev.started_at || ev.event_date)}</span>
                        </div>
                        <div style="margin-top: 10px; display: flex; gap: 6px; flex-wrap: wrap; align-items: center;">
                            <span class="plate-pill"><i class="bi bi-car-front-fill"></i> ${ev.vehicle_count} Vehicles</span>
                            ${ev.occupancy_pct ? `<span class="meta-pill" style="color:#38bdf8;border-color:rgba(56,189,248,0.25)"><i class="bi bi-percent"></i> ${ev.occupancy_pct}% Occupancy</span>` : ''}
                            ${ev.queue_length ? `<span class="meta-pill" style="color:#fb923c;border-color:rgba(251,146,60,0.25)"><i class="bi bi-hourglass-split"></i> Queue: ${ev.queue_length}</span>` : ''}
                            ${ev.status === 'active' ? '<span class="status-chip danger" style="padding:2px 6px;font-size:10px;">ACTIVE</span>' : '<span class="status-chip ready" style="padding:2px 6px;font-size:10px;">RESOLVED</span>'}
                        </div>
                    </div>
                </article>
                `;
            }).join('');

            // Bind click to open image modal
            qa('.violation-card.photo-clickable', grid).forEach(card => {
                card.addEventListener('click', () => {
                    const idx = parseInt(card.dataset.idx, 10);
                    const ev = currentEvents[idx];
                    if (ev) openPhotoModal(ev);
                });
            });

        } catch (err) {
            console.warn('Traffic captures fetch failed', err);
            if (statusEl) {
                statusEl.classList.add('error');
                statusEl.textContent = `Unable to load traffic captures: ${err.message || err}`;
            }
        }
    }

    function openPhotoModal(ev) {
        const key = ev.camera_key;
        const cam = cameras.find(c => c.camera_key === key);
        const camName = cam?.name || key || 'CCTV Camera';
        const camArea = cam?.area || '';
        const evType = (ev.event_type === 'congestion') ? 'Traffic Congestion' : 'Vehicle Queue';
        const photoUrl = getEvidenceUrl(ev.evidence_image, ev.id);
        const fallbackUrl = `${baseUrl}/analytics/traffic_event_image/${ev.id}`;

        if (window.openEvidenceModal) {
            window.openEvidenceModal({
                title: `${evType} Evidence · ${camName}`,
                subtitle: `${camArea} · Started: ${ev.started_at || ev.event_date} · Status: ${String(ev.status || '').toUpperCase()}`,
                imgUrl: photoUrl,
                fallbackUrl: fallbackUrl,
                footer: `Vehicles: ${ev.vehicle_count} · Occupancy: ${ev.occupancy_pct || 0}% · Threshold: ${ev.threshold} · ID #${ev.id}`
            });
            return;
        }

        const modal = q('#trafficPhotoModal');
        const img = q('#photoModalImg');
        const title = q('#photoModalTitle');
        const subtitle = q('#photoModalSubtitle');
        const footer = q('#photoModalFooter');
        const btnOpen = q('#btnOpenPhoto');
        if (!modal || !img) return;

        img.src = photoUrl;
        img.onerror = () => { img.src = fallbackUrl; };

        if (title) title.textContent = `${evType} Evidence · ${camName}`;
        if (subtitle) subtitle.textContent = `${camArea} · Started: ${ev.started_at || ev.event_date} · Status: ${ev.status.toUpperCase()}`;
        if (footer) footer.textContent = `Vehicles: ${ev.vehicle_count} · Occupancy: ${ev.occupancy_pct || 0}% · Threshold: ${ev.threshold} · ID #${ev.id}`;

        if (btnOpen) {
            btnOpen.onclick = () => {
                window.open(img.src, '_blank');
            };
        }

        modal.style.display = 'flex';
        document.body.classList.add('camera-modal-open');
    }

    function closePhotoModal() {
        const modal = q('#trafficPhotoModal');
        if (modal) modal.style.display = 'none';
        document.body.classList.remove('camera-modal-open');
    }

    // Modal listeners
    q('#btnClosePhotoModal')?.addEventListener('click', closePhotoModal);
    q('#trafficPhotoModal')?.addEventListener('click', (e) => {
        if (e.target.id === 'trafficPhotoModal') closePhotoModal();
    });
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') closePhotoModal();
    });

    // Filter controls
    q('#reportFromDate')?.addEventListener('change', fetchTrafficCaptures);
    q('#reportToDate')?.addEventListener('change', fetchTrafficCaptures);
    q('#reportFromTime')?.addEventListener('change', fetchTrafficCaptures);
    q('#reportToTime')?.addEventListener('change', fetchTrafficCaptures);
    q('#reportCamera')?.addEventListener('change', fetchTrafficCaptures);
    q('#reportEventType')?.addEventListener('change', fetchTrafficCaptures);
    q('#btnRefreshTraffic')?.addEventListener('click', fetchTrafficCaptures);

    q('#btnTodayTraffic')?.addEventListener('click', () => {
        const d = new Date();
        const today = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
        if (q('#reportFromDate')) q('#reportFromDate').value = today;
        if (q('#reportToDate')) q('#reportToDate').value = today;
        if (q('#reportFromTime')) q('#reportFromTime').value = '00:00';
        if (q('#reportToTime')) q('#reportToTime').value = '23:59';
        if (q('#reportCamera')) q('#reportCamera').value = '';
        if (q('#reportEventType')) q('#reportEventType').value = '';
        fetchTrafficCaptures();
    });

    // Initial load and periodic refresh
    checkModelStatus();
    fetchTrafficCaptures();
    refreshTimer = setInterval(() => {
        checkModelStatus();
        fetchTrafficCaptures();
    }, 15000);

    window.addEventListener('pagehide', () => {
        if (refreshTimer) clearInterval(refreshTimer);
    });
})();
