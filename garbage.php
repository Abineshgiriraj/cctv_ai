<?php
require __DIR__ . '/ui_common.php';
$today = date('Y-m-d');
render_page_start('garbage', 'Garbage Detection', 'Detected roadside waste with camera, area, confidence, and evidence.');
?>

<div class="operator-summary road-summary">
    <article class="operator-kpi"><span class="kpi-icon"><i class="bi bi-trash"></i></span><div><small>TOTAL DETECTIONS</small><strong id="roadTotal">0</strong><p>Selected period</p></div></article>
    <article class="operator-kpi"><span class="kpi-icon"><i class="bi bi-calendar-event"></i></span><div><small>TODAY'S DETECTIONS</small><strong id="roadHigh">0</strong><p>Events today</p></div></article>
    <article class="operator-kpi"><span class="kpi-icon"><i class="bi bi-camera-video"></i></span><div><small>UNIQUE CAMERAS</small><strong id="roadCameras">0</strong><p>Distinct camera sources</p></div></article>
    <article class="operator-kpi"><span class="kpi-icon"><i class="bi bi-geo-alt"></i></span><div><small>UNIQUE LOCATIONS</small><strong id="roadMedium">0</strong><p>Distinct areas</p></div></article>
</div>

<article class="report-panel road-filter-panel">
    <div class="report-filter-grid">
        <div class="report-field"><label for="roadFromDate">FROM DATE</label><input type="date" id="roadFromDate" value="<?= e($today) ?>"></div>
        <div class="report-field"><label for="roadToDate">TO DATE</label><input type="date" id="roadToDate" value="<?= e($today) ?>"></div>
        <div class="report-field"><label for="roadCamera">CAMERA / AREA</label><select id="roadCamera"><option value="">All Cameras</option><?php foreach ($cameras as $camera): ?><option value="<?= e($camera['camera_key']) ?>"><?= e($camera['name'] . ' · ' . $camera['area']) ?></option><?php endforeach; ?></select></div>
        <div class="report-field"><label for="roadLabel">GARBAGE TYPE</label><select id="roadLabel"><option value="">All Types</option><option value="general_litter">General Litter</option><option value="plastic_bottle">Plastic Bottle</option><option value="plastic_bag">Plastic Bag</option><option value="cigarette_butt">Cigarette Butt</option><option value="drinks_can">Drinks Can</option><option value="fast_food_packaging">Fast Food Packaging</option><option value="coffee_cup">Coffee Cup</option><option value="glass_bottle">Glass Bottle</option><option value="paper_waste">Paper Waste</option><option value="food_wrapper">Food Wrapper</option></select></div>
        <div class="report-actions"><button type="button" class="secondary" id="roadToday">Today</button><button type="button" class="primary" id="roadApply"><i class="bi bi-search"></i> Apply</button></div>
    </div>
</article>

<div class="report-message" id="roadModelStatus">Checking garbage detection model...</div>

<div class="road-layout">
    <article class="data-card road-table-card">
        <div class="data-card-head"><h3><i class="bi bi-table"></i> Garbage Report</h3><small id="roadStatus">Loading...</small></div>
        <div class="table-scroll">
            <table class="ops-table road-table" id="roadTable">
                <thead><tr><th>Date & Time</th><th>Camera</th><th>Location</th><th>Garbage Type</th><th>Confidence</th><th>Evidence</th></tr></thead>
                <tbody><tr><td colspan="6" class="empty-row">Loading garbage events...</td></tr></tbody>
            </table>
        </div>
    </article>

    <section>
        <div class="section-heading"><div><h2>Recent Evidence</h2><p>Latest saved garbage captures.</p></div></div>
        <div class="violations-grid" id="roadEvidenceGrid"></div>
    </section>
</div>

<?php render_page_end(['assets/garbage.js?v=fix-4']); ?>
