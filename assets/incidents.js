(() => {
  const q = (s, r = document) => r.querySelector(s);
  const qa = (s, r = document) => Array.from(r.querySelectorAll(s));
  const config = window.CCTV_UI_CONFIG || {};
  const baseUrl = config.baseUrl || 'http://127.0.0.1:5000';
  const cameras = Array.isArray(config.cameras) ? config.cameras : [];
  const cameraMap = new Map(cameras.map(cam => [cam.camera_key, cam]));

  const esc = (v) => String(v ?? '')
    .replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
    .replaceAll('"','&quot;').replaceAll("'",'&#039;');
  const setText = (id, v) => { const el = q('#' + id); if (el) el.textContent = v; };
  const labelType = (v) => v === 'accident' ? 'Accident' : v === 'road_obstruction' ? 'Road Obstruction' : v;

  function render(data) {
    const rows = data.events || [];
    const summary = data.summary || {};
    setText('incidentTotal', Number(summary.total || 0).toLocaleString('en-IN'));
    setText('incidentAccidents', Number(summary.accident || 0).toLocaleString('en-IN'));
    setText('incidentObstructions', Number(summary.road_obstruction || 0).toLocaleString('en-IN'));
    setText('incidentCameras', Number(summary.cameras || 0).toLocaleString('en-IN'));
    setText('incidentStatus', rows.length ? `${rows.length} event(s) shown` : 'No incidents found');

    const tbody = q('#incidentTable tbody');
    if (tbody) {
      tbody.innerHTML = rows.length ? rows.map(row => {
        const cam = cameraMap.get(row.camera_key) || {};
        const when = row.captured_at ? new Date(row.captured_at.replace(' ', 'T')).toLocaleString('en-IN') : '';
        return `<tr>
          <td>${esc(when)}</td>
          <td><b>${esc(cam.name || row.camera_key)}</b><br><code>${esc(row.camera_key)}</code></td>
          <td>${esc(cam.area || '')}</td>
          <td>${esc(labelType(row.incident_type))}</td>
          <td>${esc(row.severity || '')}</td>
          <td><b>${Math.round(Number(row.confidence || 0) * 100)}%</b></td>
          <td><button class="evidence-btn" type="button" data-incident-id="${Number(row.id)}"><i class="bi bi-image"></i> View</button></td>
        </tr>`;
      }).join('') : '<tr><td colspan="7" class="empty-row">No incidents found for this period.</td></tr>';
    }

    function openIncidentModal(row) {
      const cam = cameraMap.get(row.camera_key) || {};
      const name = cam.name || row.camera_key || 'CCTV Camera';
      const area = cam.area || '';
      const photoUrl = window.getEvidenceUrl(row.evidence_image, row.id, 'incident');
      const fallbackUrl = `${baseUrl}/analytics/incident_image/${row.id}`;
      const conf = Math.round(Number(row.confidence || 0) * 100);
      const isAccident = (row.incident_type === 'accident');
      const titleLabel = isAccident ? 'Accident Collision Evidence' : 'Road Obstruction Evidence';

      window.openEvidenceModal({
        title: `${titleLabel} · ${name}`,
        subtitle: `${area} · Detected: ${row.captured_at || ''} · Severity: ${row.severity || 'Normal'}`,
        imgUrl: photoUrl,
        fallbackUrl: fallbackUrl,
        footer: `Type: ${labelType(row.incident_type)} · Severity: ${row.severity || 'Normal'} · AI Confidence: ${conf}% · Event ID #${row.id}`
      });
    }

    const grid = q('#incidentEvidenceGrid');
    if (grid) {
      grid.innerHTML = rows.slice(0, 36).map((row, idx) => {
        const cam = cameraMap.get(row.camera_key) || {};
        const name = cam.name || row.camera_key || 'CCTV Camera';
        const area = cam.area || 'Monitored Area';
        const photoUrl = window.getEvidenceUrl(row.evidence_image, row.id, 'incident');
        const fallbackUrl = `${baseUrl}/analytics/incident_image/${row.id}`;
        const conf = Math.round(Number(row.confidence || 0) * 100);
        const isAccident = (row.incident_type === 'accident');
        const chipClass = isAccident ? 'danger' : 'warning';
        const chipLabel = isAccident ? 'ACCIDENT DETECTED' : 'ROAD OBSTRUCTION';

        return `<article class="violation-card photo-clickable" data-idx="${idx}">
          <div class="violation-image">
            <img src="${photoUrl}" alt="Incident evidence" loading="lazy" onerror="this.onerror=null; this.src='${fallbackUrl}';">
          </div>
          <div class="violation-body">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
              <b title="${esc(name)}">${esc(name)}</b>
              <span class="status-chip ${chipClass}">${chipLabel}</span>
            </div>
            <div class="violation-meta">
              <span><i class="bi bi-geo-alt"></i> ${esc(area)}</span>
              <span><i class="bi bi-clock"></i> ${esc(row.captured_at || '')}</span>
            </div>
            <div style="margin-top: 10px; display: flex; gap: 6px; flex-wrap: wrap; align-items: center;">
              ${isAccident ? `
                <span class="plate-pill" style="color:#ef4444;background:rgba(239,68,68,0.1);border-color:rgba(239,68,68,0.25)"><i class="bi bi-exclamation-octagon-fill"></i> ${esc(row.severity || 'Critical')}</span>
                <span class="meta-pill" style="color:#38bdf8;border-color:rgba(56,189,248,0.25)"><i class="bi bi-shield-check"></i> ${conf}% Conf</span>
              ` : `
                <span class="plate-pill" style="color:#fb923c;background:rgba(251,146,60,0.1);border-color:rgba(251,146,60,0.25)"><i class="bi bi-sign-stop"></i> ${esc(row.severity || 'Obstruction')}</span>
                <span class="meta-pill" style="color:#38bdf8;border-color:rgba(56,189,248,0.25)"><i class="bi bi-activity"></i> Score: ${conf}%</span>
              `}
            </div>
          </div>
        </article>`;
      }).join('');

      qa('.violation-card.photo-clickable', grid).forEach(card => {
        card.addEventListener('click', () => {
          const idx = parseInt(card.dataset.idx, 10);
          const row = rows[idx];
          if (row) openIncidentModal(row);
        });
      });
    }

    document.querySelectorAll('[data-incident-id]').forEach(btn => {
      btn.addEventListener('click', () => {
        const rowId = btn.dataset.incidentId;
        const rowData = rows.find(r => String(r.id) === String(rowId));
        if (rowData) openIncidentModal(rowData);
      });
    });
  }

  async function load() {
    const today = new Date().toLocaleDateString('en-CA');
    const params = new URLSearchParams({
      from_date: q('#incidentFromDate')?.value || today,
      to_date: q('#incidentToDate')?.value || q('#incidentFromDate')?.value || today,
      camera_key: q('#incidentCamera')?.value || '',
      incident_type: q('#incidentType')?.value || '',
      limit: '250',
      t: String(Date.now())
    });

    setText('incidentStatus', 'Loading...');
    try {
      const response = await fetch(`${baseUrl}/analytics/incidents?${params.toString()}`, {cache:'no-store'});
      const data = await response.json().catch(() => ({}));
      if (!response.ok || !data.ok) throw new Error(data.detail || data.error || `HTTP ${response.status}`);
      render(data);
    } catch (err) {
      setText('incidentStatus', `Unable to load incidents: ${err.message || err}`);
      const tbody = q('#incidentTable tbody');
      if (tbody) tbody.innerHTML = '<tr><td colspan="7" class="empty-row">Incident API is unavailable.</td></tr>';
    }
  }

  q('#incidentApply')?.addEventListener('click', load);
  q('#incidentFromDate')?.addEventListener('change', load);
  q('#incidentToDate')?.addEventListener('change', load);
  q('#incidentCamera')?.addEventListener('change', load);
  q('#incidentType')?.addEventListener('change', load);
  q('#incidentToday')?.addEventListener('click', () => {
    const today = new Date().toLocaleDateString('en-CA');
    if (q('#incidentFromDate')) q('#incidentFromDate').value = today;
    if (q('#incidentToDate')) q('#incidentToDate').value = today;
    load();
  });

  load();
  setInterval(load, 10000);
})();

