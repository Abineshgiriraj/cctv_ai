<?php
require __DIR__ . '/ui_common.php';
render_page_start('violations', 'Helmet Violations', 'Confirmed no-helmet violations with captured evidence and plate details when available.');
?>
<article class="report-panel" id="violations">
    <div class="report-filter-grid">
        <div class="report-field"><label for="reportFromDate">FROM DATE</label><input type="date" id="reportFromDate" value="<?= e(date('Y-m-d')) ?>"></div>
        <div class="report-field"><label for="reportToDate">TO DATE</label><input type="date" id="reportToDate" value="<?= e(date('Y-m-d')) ?>"></div>
        <div class="report-field"><label for="reportFromTime">FROM TIME</label><input type="time" id="reportFromTime" value="00:00"></div>
        <div class="report-field"><label for="reportToTime">TO TIME</label><input type="time" id="reportToTime" value="23:59"></div>
        <div class="report-field"><label for="reportCamera">CAMERA</label><select id="reportCamera"><option value="">All Cameras</option><?php foreach ($cameras as $camera): ?><option value="<?= e($camera['camera_key']) ?>"><?= e($camera['name'] . ' · ' . $camera['area']) ?></option><?php endforeach; ?></select></div>
        <div class="report-actions"><button type="button" class="secondary" id="btnTodayViolations">Today</button><button type="button" class="primary" id="btnRefreshViolations"><i class="bi bi-search"></i> Apply</button></div>
    </div>
    <div class="report-message" id="helmetModelStatus">Checking helmet detection model...</div>
    <div class="report-message" id="violationStatus">Loading recent violations...</div>
    <div class="violations-grid" id="violationsGrid" style="margin-top: 20px;"></div>
</article>
<?php render_page_end(); ?>
