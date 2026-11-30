"""
FloodWorker Module for CivicVision Nexus.

Background queue and threading orchestrator for AI-based Road Flooding Detection.
Features:
- Completely decoupled from frontend / live monitoring UI
- Asynchronous bounded execution queue using latest OpenCV frames
- Shared model inference worker (loads YOLOv8 segmentation model once)
- Configurable processing interval per camera (default 2-5 seconds)
- Supports pilot camera filtering (e.g. 5-10 pilot cameras)
- Thread-safe submission from stream_server / stream_server_mysql
- Graceful error isolation (never blocks vehicle detection or server operations)
"""

import time
import logging
import threading
from collections import OrderedDict
from typing import Dict, Any, Optional, Callable, List

log = logging.getLogger("flood_worker")


class FloodWorker:
    def __init__(
        self,
        detector,
        active_check_fn: Optional[Callable[[str], bool]] = None,
        limit: int = 20,
        interval_seconds: float = 3.0,
        flood_enabled_keys: Optional[List[str]] = None,
    ):
        """
        :param detector: Instance of FloodDetector
        :param active_check_fn: Optional function to verify if camera is active
        :param limit: Bounded queue size
        :param interval_seconds: Minimum interval between flood inference runs per camera
        :param flood_enabled_keys: List of camera keys enabled for flood pilot
        """
        self.detector = detector
        self.active_check = active_check_fn or (lambda key: True)
        self.limit = limit
        self.interval_seconds = interval_seconds
        self.flood_enabled_keys = set(flood_enabled_keys) if flood_enabled_keys else None

        self.pending = OrderedDict()
        self.condition = threading.Condition()
        self.last_processed: Dict[str, float] = {}
        self._running = True

        self.worker_thread = threading.Thread(
            target=self._run,
            name="flood-ai-worker",
            daemon=True,
        )
        self.worker_thread.start()
        log.info(
            "Flood worker started: interval=%.1fs bounded_limit=%d pilot_keys=%s",
            self.interval_seconds,
            self.limit,
            list(self.flood_enabled_keys) if self.flood_enabled_keys else "all",
        )

    def is_pilot_enabled(self, camera_key: str) -> bool:
        if self.flood_enabled_keys is None:
            return True
        return camera_key in self.flood_enabled_keys

    def submit(self, camera: Dict[str, Any], frame) -> bool:
        """
        Thread-safe submission of the latest captured OpenCV frame.
        Replaces older frame for the same camera if still pending (prevents lag).
        """
        if not self._running or frame is None:
            return False

        key = camera.get("camera_key", "")
        if not key or not self.is_pilot_enabled(key):
            return False

        now = time.time()
        last_t = self.last_processed.get(key, 0.0)
        if now - last_t < self.interval_seconds:
            # Skip submission if camera was processed very recently
            return False

        with self.condition:
            # Overwrite or append frame
            self.pending[key] = (camera, frame.copy())
            while len(self.pending) > self.limit:
                self.pending.popitem(last=False)
            self.condition.notify()
            return True

    def _run(self):
        log.info("Flood worker background thread entered loop.")
        while self._running:
            try:
                with self.condition:
                    while not self.pending and self._running:
                        self.condition.wait(timeout=1.0)
                    if not self._running:
                        break
                    key, (camera, frame) = self.pending.popitem(last=False)

                if not self.active_check(key):
                    continue

                self.last_processed[key] = time.time()
                t0 = time.perf_counter()
                
                # Run flood detection pipeline
                result = self.detector.process_camera_frame(camera, frame)
                duration_ms = (time.perf_counter() - t0) * 1000.0

                action = result.get("event_action", "none")
                if action != "none":
                    log.info(
                        "Flood worker event result: camera=%s action=%s coverage=%.1f%% duration=%.1fms",
                        key, action, result.get("coverage_pct", 0.0), duration_ms
                    )

            except Exception as exc:
                log.exception("Flood worker error during background inference: %s", exc)
                time.sleep(0.1)

        log.info("Flood worker stopped gracefully.")

    def stop(self):
        self._running = False
        with self.condition:
            self.condition.notify_all()
