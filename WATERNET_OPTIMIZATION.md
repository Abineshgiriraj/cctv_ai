# WaterNet optimization pilot

This branch keeps the existing LinkNet EfficientNet-B4 checkpoint. No training,
database schema change, or model download is required. Use the root application.

Defaults: pixel probability 0.70 (WATERNET_PIXEL_THRESHOLD), region score 0.75
(WATERNET_MIN_REGION_CONFIDENCE). These are conservative pilot settings, not
validated thresholds. Camera coverage settings remain in flood_camera_config.
Cameras without a road ROI may save suspected-water alerts after consecutive positive fresh frames. Full-frame coverage is not road coverage. Review all alerts. The quality gate is heuristic and requires local validation.
Configure normalized polygon coordinates in the existing road_roi_polygon field
and restart the backend to reload configuration. Do not apply a generic polygon
to all cameras. Existing alerts and images are retained; older annotations cannot
be improved retroactively without original masks. Review original evidence.

The worker reads fresh frames immediately before inference, rejects stale and
repeated timestamps, and selects the least recently attempted eligible camera on every job, so newly online cameras join automatically. This reduces stale processing; actual throughput depends on
hardware. The legacy automatic flood worker is disabled by default; the existing
test preview remains available. Strict checkpoint loading may reveal incompatible
checkpoint/model library versions; if so, do not bypass the validation.

Run offline tests from the root using the existing Python environment:
`python -m unittest discover -s tests -p test_waternet_quality.py`
`python -m py_compile waternet_quality.py waternet_detector.py waternet_worker.py stream_server_mysql.py`

Before production: verify model startup log, actual road ROI, dry/wet/flood/night
frames, alert evidence, and live monitoring latency. No real-world accuracy or
speed improvement is guaranteed by these changes. Do not run existing integration
tests against production databases because some insert events.
