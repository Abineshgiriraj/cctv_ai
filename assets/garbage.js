(() => {
  const q = (s, r = document) => r.querySelector(s);
  const qa = (s, r = document) => Array.from(r.querySelectorAll(s));
  const config = window.CCTV_UI_CONFIG || {};
  const baseUrl = config.baseUrl || 'http://127.0.0.1:5000';
  const cameras = Array.isArray(config.cameras) ? config.cameras : [];
  const cameraMap = new Map(cameras.map(cam => [cam.camera_key, cam]));

  const esc = (v) => String(v ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#039;');
  const fmt = (v) => Number(v || 0).toLocaleString('en-IN');
  const camName = (key) => cameraMap.get(key)?.name || key || 'Camera';
  const camArea = (key) => cameraMap.get(key)?.area || 'Unknown Area';
  const setText = (id, v) => { const el = q(`#${id}`); if (el) el.textContent = v; };
  const formatLabel = (lbl) => (lbl || 'Unknown').split('_').map(w => w.charAt(0).toUpperCase() + w.slice(1)).join(' ');

  async function loadGarbageModelStatus() {
    const el = q('#roadModelStatus');
    if (!el) return;
    el.style.display = 'none';
    return;
    try {
      const response = await fetch(`${baseUrl}/advanced/status?t=${Date.now()}`, {cache:'no-store'});
      const data = await response.json().catch(() => ({}));
      const road = data?.models?.garbage || {};
      el.classList.remove('error', 'success');
      if (response.ok && road.loaded) {
        const classes = road.classes ? Object.values(road.classes).join(', ') : '';
        el.classList.add('success');
        el.textContent = `Garbage model ready${classes ? ` Â· Classes: ${classes}` : ''}`;
      } else {
        el.classList.add('error');
        el.textContent = `Garbage model not loaded Â· ${road.resolved_path || road.configured_path || 'models/garbage.pt'}`;
      }
    } catch (err) {
      el.classList.add('error');
      el.textContent = `Unable to read model status: ${err.message || err}`;
    }
  }

  function render(data) {
    const rows = data.events || [];
    const summary = data.summary || {};
    
    // Calculate unique areas
    const areas = new Set(rows.map(r => camArea(r.camera_key || r.camera_ip)));

    setText('roadTotal', fmt(summary.total));
    setText('roadHigh', fmt(summary.today));
    setText('roadCameras', fmt(summary.cameras));
    setText('roadMedium', fmt(areas.size));
    setText('roadStatus', `${rows.length} event(s) shown`);

    const tbody = q('#roadTable tbody');
    if (tbody) {
      tbody.innerHTML = rows.length ? rows.map((row) => {
        const when = row.captured_at ? new Date(row.captured_at.replace(' ', 'T')).toLocaleString('en-IN') : '';
        return `<tr>
          <td>${esc(when)}</td>
          <td><b>${esc(camName(row.camera_key || row.camera_ip))}</b><br><code>${esc(row.camera_key || row.camera_ip)}</code></td>
          <td>${esc(camArea(row.camera_key || row.camera_ip))}</td>
          <td>${esc(formatLabel(row.model_label))}</td>
          <td><b>${Math.round(Number(row.confidence || 0) * 100)}%</b></td>
          <td><button class="evidence-btn" type="button" data-road-id="${Number(row.id)}"><i class="bi bi-image"></i> View</button></td>
        </tr>`;
      }).join('') : '<tr><td colspan="6" class="empty-row">No garbage events found for this period.</td></tr>';
    }

    function openGarbageModal(row) {
      const key = row.camera_key || row.camera_ip;
      const name = camName(key);
      const area = camArea(key);
      const photoUrl = window.getEvidenceUrl(row.evidence_image, row.id);
      const fallbackUrl = `${baseUrl}/analytics/road_event_image/${row.id}`;
      const conf = Math.round(Number(row.confidence || 0) * 100);

      window.openEvidenceModal({
        title: `Garbage Detection Evidence · ${name}`,
        subtitle: `${area} · Detected: ${row.captured_at || ''}`,
        imgUrl: photoUrl,
        fallbackUrl: fallbackUrl,
        footer: `Waste Category: ${formatLabel(row.model_label)} · AI Confidence: ${conf}% · Event ID #${row.id}`
      });
    }

    const grid = q('#roadEvidenceGrid');
    if (grid) {
      grid.innerHTML = rows.slice(0, 36).map((row, idx) => {
        const key = row.camera_key || row.camera_ip;
        const name = camName(key);
        const area = camArea(key);
        const photoUrl = window.getEvidenceUrl(row.evidence_image, row.id);
        const fallbackUrl = `${baseUrl}/analytics/road_event_image/${row.id}`;
        const conf = Math.round(Number(row.confidence || 0) * 100);

        return `<article class="violation-card photo-clickable" data-idx="${idx}">
          <div class="violation-image">
            <img src="${photoUrl}" alt="Garbage evidence" loading="lazy" onerror="this.onerror=null; this.src='${fallbackUrl}';">
          </div>
          <div class="violation-body">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
              <b title="${esc(name)}">${esc(name)}</b>
              <span class="status-chip warning">${esc(formatLabel(row.model_label))}</span>
            </div>
            <div class="violation-meta">
              <span><i class="bi bi-geo-alt"></i> ${esc(area)}</span>
              <span><i class="bi bi-clock"></i> ${esc(row.captured_at || '')}</span>
            </div>
            <div style="margin-top: 10px; display: flex; gap: 6px; flex-wrap: wrap; align-items: center;">
              <span class="plate-pill" style="color:#34d399;background:rgba(52,211,153,0.1);border-color:rgba(52,211,153,0.25)"><i class="bi bi-trash-fill"></i> Litter Detected</span>
              <span class="meta-pill" style="color:#38bdf8;border-color:rgba(56,189,248,0.25)"><i class="bi bi-shield-check"></i> ${conf}% Conf</span>
            </div>
          </div>
        </article>`;
      }).join('');

      qa('.violation-card.photo-clickable', grid).forEach(card => {
        card.addEventListener('click', () => {
          const idx = parseInt(card.dataset.idx, 10);
          const row = rows[idx];
          if (row) openGarbageModal(row);
        });
      });
    }

    document.querySelectorAll('[data-road-id]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const rowId = btn.dataset.roadId;
        const rowData = rows.find(r => String(r.id) === String(rowId));
        if (rowData) openGarbageModal(rowData);
      });
    });
  }

  async function loadGarbageReport() {
    const today = new Date().toLocaleDateString('en-CA');
    const fromDate = q('#roadFromDate')?.value || today;
    const toDate = q('#roadToDate')?.value || fromDate;
    const cameraKey = q('#roadCamera')?.value || '';
    const label = q('#roadLabel')?.value || '';
    setText('roadStatus', 'Loading...');
    const url = `${baseUrl}/analytics/garbage_report?from_date=${encodeURIComponent(fromDate)}&to_date=${encodeURIComponent(toDate)}&camera_key=${encodeURIComponent(cameraKey)}&label=${encodeURIComponent(label)}&limit=250&t=${Date.now()}`;
    try {
      const response = await fetch(url, {cache:'no-store'});
      const data = await response.json().catch(() => ({}));
      if (!response.ok || !data.ok) throw new Error(data.detail || data.error || `HTTP ${response.status}`);
      render(data);
    } catch (err) {
      console.warn('Garbage report error:', err);
      setText('roadStatus', `Unable to load garbage report: ${err.message || err}`);
      const tbody = q('#roadTable tbody');
      if (tbody) tbody.innerHTML = '<tr><td colspan="6" class="empty-row">Garbage report API is unavailable.</td></tr>';
    }
  }

  q('#roadApply')?.addEventListener('click', loadGarbageReport);
  q('#roadFromDate')?.addEventListener('change', loadGarbageReport);
  q('#roadToDate')?.addEventListener('change', loadGarbageReport);
  q('#roadCamera')?.addEventListener('change', loadGarbageReport);
  q('#roadLabel')?.addEventListener('change', loadGarbageReport);
  q('#roadToday')?.addEventListener('click', () => {
    const today = new Date().toLocaleDateString('en-CA');
    if (q('#roadFromDate')) q('#roadFromDate').value = today;
    if (q('#roadToDate')) q('#roadToDate').value = today;
    loadGarbageReport();
  });

  loadGarbageModelStatus();
  loadGarbageReport();
  setInterval(loadGarbageModelStatus, 15000);
  setInterval(loadGarbageReport, 10000);
})();

