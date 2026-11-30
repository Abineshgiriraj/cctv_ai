"""
WaterNetDetector Module for CivicVision Nexus.

Adapts the official V-FloodNet pretrained WaterNet image segmentation model:
- Architecture: LinkNet with EfficientNet-B4 backbone
- Pretrained weights: records/link_efficientb4_model.pth
- Expected Input: 416x416 RGB image normalized with ImageNet stats
- Output: 1-channel binary water segmentation mask (probability thresholded at 0.5)
- Road ROI integration, water coverage percentage, contour boundary rendering
- Full compatibility with existing CivicVision Nexus camera buffers and flood_test.php
- STRICT DB SAFETY: Standalone inference and test evidence saving only, no writes to flood_events.
"""

import os
import sys
import json
from pathlib import Path

# Bridge to isolated .venv_waternet packages if not already present
_pkg_path = Path(__file__).resolve().parent / ".venv_waternet" / "Lib" / "site-packages"
if _pkg_path.exists() and str(_pkg_path) not in sys.path:
    sys.path.insert(0, str(_pkg_path))

import time
import base64
import logging
import threading
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any

import cv2
import numpy as np
import torch
import torch.nn as nn
import pymysql
from waternet_quality import filter_water, render_water_outline, screening_decision, visibility_metrics

# Set thread constraints for predictable CPU performance on Windows Server
torch.set_num_threads(2)
os.environ["OMP_NUM_THREADS"] = "1"

# Compatibility shim for older unpicklers/checkpoints
try:
    import efficientnet_pytorch.utils as ep_utils
    if not hasattr(ep_utils, 'Identity'):
        ep_utils.Identity = nn.Identity
except ImportError:
    pass

try:
    import segmentation_models_pytorch as smp
    if hasattr(smp, 'decoders') and hasattr(smp.decoders, 'linknet'):
        sys.modules['segmentation_models_pytorch.linknet'] = smp.decoders.linknet
        sys.modules['segmentation_models_pytorch.linknet.model'] = smp.decoders.linknet
    elif hasattr(smp, 'linknet'):
        sys.modules['segmentation_models_pytorch.linknet'] = smp.linknet
except ImportError:
    smp = None

log = logging.getLogger("waternet_detector")


class WaterNetDetector:
    """
    Adapter for V-FloodNet WaterNet image segmentation model (LinkNet EfficientNet-B4).
    """

    _instance = None
    _singleton_lock = threading.Lock()

    @classmethod
    def get_instance(cls, **kwargs):
        """Thread-safe singleton pattern to avoid redundant model loading."""
        with cls._singleton_lock:
            if cls._instance is None:
                cls._instance = cls(**kwargs)
            return cls._instance

    def __init__(
        self,
        checkpoint_path: Optional[str] = None,
        db_config: Optional[Dict[str, Any]] = None,
        base_dir: Optional[str] = None,
        device: str = "cpu",
        img_size: int = 416,
        water_threshold: float = 0.5,
        default_coverage_threshold: float = 15.0,
    ):
        self.base_dir = Path(base_dir) if base_dir else Path(__file__).resolve().parent
        self.device = torch.device(device)
        self.img_size = img_size
        self.water_threshold = float(os.getenv("WATERNET_PIXEL_THRESHOLD", "0.70"))
        if not 0.5 <= self.water_threshold <= 0.99:
            raise ValueError("WATERNET_PIXEL_THRESHOLD must be between 0.5 and 0.99")
        self.min_region_confidence = float(os.getenv("WATERNET_MIN_REGION_CONFIDENCE", "0.75"))
        if not 0.5 <= self.min_region_confidence <= 0.99:
            raise ValueError("Invalid WATERNET_MIN_REGION_CONFIDENCE")
        self.default_coverage_threshold = default_coverage_threshold

        self.db_config = db_config or {
            "host": os.getenv("DB_HOST", "127.0.0.1"),
            "port": int(os.getenv("DB_PORT", 3306)),
            "user": os.getenv("DB_USER", "root"),
            "password": os.getenv("DB_PASSWORD", ""),
            "database": os.getenv("DB_NAME", "cctv_ai_dev"),
        }

        resolved_checkpoint = checkpoint_path or os.getenv("WATERNET_CHECKPOINT_PATH")
        if not resolved_checkpoint:
            candidate = self.base_dir / "records" / "link_efficientb4_model.pth"
            resolved_checkpoint = str(candidate)

        self.checkpoint_path = resolved_checkpoint
        self.model = None
        self.model_loaded = False
        self.lock = threading.Lock()

        # Normalization constants (ImageNet standard used by V-FloodNet)
        self.mean = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(1, 1, 3)
        self.std = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(1, 1, 3)

        # Cache for camera configs (ROI, thresholds)
        self.camera_configs: Dict[str, Dict[str, Any]] = {}
        self._last_test_save_time: Dict[str, float] = {}

        self._load_model()
        self._load_camera_configs_from_db()

    def _load_model(self):
        """Loads WaterNet LinkNet EfficientNet-B4 architecture and checkpoint."""
        if not os.path.exists(self.checkpoint_path):
            log.warning("WaterNet checkpoint not found at: %s", self.checkpoint_path)
            self.model_loaded = False
            return

        try:
            log.info("Loading WaterNet LinkNet-B4 from %s ...", self.checkpoint_path)
            # Create Linknet model with EfficientNet-B4 backbone
            model = smp.Linknet(
                encoder_name="efficientnet-b4",
                encoder_depth=5,
                encoder_weights=None,
                in_channels=3,
                classes=1,
                activation="sigmoid",
            )

            # Load checkpoint safely
            checkpoint_obj = torch.load(self.checkpoint_path, map_location="cpu", weights_only=False)
            if isinstance(checkpoint_obj, dict):
                state_dict = checkpoint_obj
            elif hasattr(checkpoint_obj, "state_dict"):
                state_dict = checkpoint_obj.state_dict()
            else:
                raise ValueError("Unrecognized checkpoint format: neither dict nor nn.Module")

            # Reject incomplete or incompatible weights instead of running random layers.
            if isinstance(state_dict.get("state_dict"), dict):
                state_dict = state_dict["state_dict"]
            elif isinstance(state_dict.get("model_state_dict"), dict):
                state_dict = state_dict["model_state_dict"]
            if state_dict and all(k.startswith("module.") for k in state_dict):
                state_dict = {k[7:]: v for k, v in state_dict.items()}
            model.load_state_dict(state_dict, strict=True)
            model.to(self.device)
            model.eval()

            self.model = model
            self.model_loaded = True
            log.info("WaterNet model successfully initialized on device=%s", self.device)
        except Exception as exc:
            log.exception("Failed to load WaterNet model: %s", exc)
            self.model = None
            self.model_loaded = False

    def _get_db_connection(self):
        return pymysql.connect(
            host=self.db_config.get("host", "127.0.0.1"),
            port=int(self.db_config.get("port", 3306)),
            user=self.db_config.get("user", "root"),
            password=self.db_config.get("password", ""),
            database=self.db_config.get("database", "cctv_ai_dev"),
            charset="utf8mb4",
            autocommit=False,
            connect_timeout=3,
            cursorclass=pymysql.cursors.DictCursor,
        )

    def _load_camera_configs_from_db(self):
        """Loads existing camera ROI and threshold configs from flood_camera_config table."""
        try:
            with self._get_db_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT camera_key, enabled, water_coverage_threshold,
                               min_confidence, consecutive_required, clear_consecutive_required,
                               cooldown_seconds, road_roi_polygon
                        FROM flood_camera_config
                    """)
                    rows = cur.fetchall()
                    for r in rows:
                        poly = None
                        if r.get("road_roi_polygon"):
                            try:
                                poly = json.loads(r["road_roi_polygon"]) if isinstance(r["road_roi_polygon"], str) else r["road_roi_polygon"]
                            except Exception:
                                poly = None
                        self.camera_configs[r["camera_key"]] = {
                            "enabled": bool(r.get("enabled", 1)),
                            "water_coverage_threshold": float(r.get("water_coverage_threshold", self.default_coverage_threshold)),
                            "min_confidence": float(r.get("min_confidence", 0.5)),
                            "consecutive_required": int(r.get("consecutive_required", 3)),
                            "clear_consecutive_required": int(r.get("clear_consecutive_required", 5)),
                            "cooldown_seconds": int(r.get("cooldown_seconds", 300)),
                            "roi_polygon": poly,
                        }
            log.info("Loaded %d camera ROI configs for WaterNet", len(self.camera_configs))
        except Exception as exc:
            log.warning("Could not load camera configs from DB: %s. Using defaults.", exc)

    def get_camera_config(self, camera_key: str) -> Dict[str, Any]:
        """Returns config for camera, falling back to default full-frame ROI if none saved."""
        if camera_key in self.camera_configs:
            return self.camera_configs[camera_key]
        return {
            "enabled": True,
            "water_coverage_threshold": self.default_coverage_threshold,
            "min_confidence": 0.5,
            "consecutive_required": 3,
            "clear_consecutive_required": 5,
            "cooldown_seconds": 300,
            "roi_polygon": None,
        }

    def _create_roi_mask(self, h: int, w: int, roi_polygon: Optional[List]) -> Tuple[np.ndarray, int]:
        """Creates binary mask (255 inside ROI, 0 outside) and returns total ROI pixel count."""
        mask = np.zeros((h, w), dtype=np.uint8)
        if roi_polygon and len(roi_polygon) >= 3:
            pts = []
            for p in roi_polygon:
                px = float(p[0])
                py = float(p[1])
                x = int(px * w if px <= 1.0 else px)
                y = int(py * h if py <= 1.0 else py)
                pts.append([np.clip(x, 0, w - 1), np.clip(y, 0, h - 1)])
            pts_np = np.array([pts], dtype=np.int32)
            cv2.fillPoly(mask, pts_np, 255)
        else:
            mask.fill(255)

        total_pixels = int(cv2.countNonZero(mask))
        return mask, total_pixels

    def preprocess(self, frame_bgr: np.ndarray) -> Tuple[torch.Tensor, Tuple[int, int]]:
        """
        Preprocesses OpenCV BGR frame for WaterNet LinkNet-B4:
        1. Convert BGR to RGB
        2. Resize to 416 x 416
        3. Normalize to [0, 1] and apply ImageNet mean and std
        4. Transpose to (1, 3, 416, 416) FloatTensor
        """
        h_orig, w_orig = frame_bgr.shape[:2]
        frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(frame_rgb, (self.img_size, self.img_size), interpolation=cv2.INTER_LINEAR)

        # Normalize to [0.0, 1.0]
        norm = resized.astype(np.float32) / 255.0
        # ImageNet standardization
        norm = (norm - self.mean) / self.std

        # Shape: (1, 3, H, W)
        tensor = torch.from_numpy(norm.transpose(2, 0, 1)).unsqueeze(0).float()
        return tensor.to(self.device), (h_orig, w_orig)

    def predict(self, frame_bgr: np.ndarray, return_probability=False):
        """
        Executes WaterNet inference.
        Returns:
            - water_mask_full: np.ndarray (H, W) uint8 with values 0 or 255
            - mean_water_prob: float (average sigmoid probability over water pixels, or 0.0)
            - inference_ms: float (duration in ms)
        """
        if not self.model_loaded or self.model is None:
            raise RuntimeError("WaterNet model is not loaded.")

        with self.lock:
            tensor, (h_orig, w_orig) = self.preprocess(frame_bgr)
            t0 = time.perf_counter()
            with torch.inference_mode():
                out_prob = self.model(tensor)  # (1, 1, 416, 416)
            inference_ms = (time.perf_counter() - t0) * 1000.0

            prob_map = out_prob.squeeze().cpu().numpy()  # (416, 416) float [0, 1]

            if not np.isfinite(prob_map).all() or prob_map.min() < 0 or prob_map.max() > 1:
                raise ValueError("Invalid WaterNet probability map")
            if return_probability:
                full = cv2.resize(prob_map, (w_orig, h_orig), interpolation=cv2.INTER_LINEAR)
                return full, inference_ms

            # Backward-compatible binary prediction
            water_bin_416 = (prob_map >= self.water_threshold).astype(np.uint8)

            # Compute mean probability of water pixels
            water_pixels_416 = prob_map[prob_map >= self.water_threshold]
            mean_prob = float(np.mean(water_pixels_416)) if len(water_pixels_416) > 0 else 0.0

            # Resize binary mask back to original CCTV frame dimensions
            water_mask_full = cv2.resize(
                water_bin_416,
                (w_orig, h_orig),
                interpolation=cv2.INTER_NEAREST,
            ) * 255

            return water_mask_full.astype(np.uint8), mean_prob, inference_ms

    def preview_frame_inference(
        self,
        camera: Dict[str, Any],
        frame: np.ndarray,
        save_test_evidence: bool = True,
        evidence_cooldown_seconds: int = 60,
    ) -> Dict[str, Any]:
        """
        Performs WaterNet inference on an existing CCTV frame for live test preview.
        Directly compatible with flood_test.php schema.
        """
        camera_key = camera.get("camera_key", "")
        if frame is None or frame.size == 0:
            return {"status": "Camera offline", "error": "empty_frame"}

        if not self.model_loaded or self.model is None:
            return {"status": "Model unavailable", "error": "waternet_not_loaded"}

        h, w = frame.shape[:2]
        cfg = self.get_camera_config(camera_key)
        roi_polygon = cfg.get("roi_polygon")
        has_custom_roi = bool(roi_polygon and len(roi_polygon) >= 3)
        roi_mask, total_roi_pixels = self._create_roi_mask(h, w, roi_polygon)

        # Execute WaterNet LinkNet inference
        try:
            probability, inference_ms = self.predict(frame, return_probability=True)
        except Exception as exc:
            log.exception("WaterNet preview inference error on %s: %s", camera_key, exc)
            return {"status": "Processing error", "error": str(exc)}

        water_in_roi, coverage_pct, mean_prob = filter_water(probability, roi_mask, self.water_threshold)
        water_pixels = int(cv2.countNonZero(water_in_roi))
        annotated = render_water_outline(frame, water_in_roi)

        # 1. Draw Road ROI if configured
        if has_custom_roi:
            roi_pts = []
            for p in roi_polygon:
                px = float(p[0])
                py = float(p[1])
                x = int(px * w if px <= 1.0 else px)
                y = int(py * h if py <= 1.0 else py)
                roi_pts.append([np.clip(x, 0, w - 1), np.clip(y, 0, h - 1)])
            cv2.polylines(annotated, [np.array(roi_pts, dtype=np.int32)], isClosed=True, color=(0, 255, 0), thickness=2)
            cv2.putText(annotated, "ROAD ROI", (roi_pts[0][0] + 5, roi_pts[0][1] + 20),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)

        # A full-frame prediction is a screening result, not road coverage.
        min_conf = max(self.min_region_confidence, float(cfg.get("min_confidence", 0.5)))
        quality = visibility_metrics(frame)
        decision = screening_decision(coverage_pct, mean_prob, cfg.get("water_coverage_threshold", self.default_coverage_threshold), min_conf, has_custom_roi)
        if quality["poor_visibility"]:
            det_status = "Unable to verify - poor visibility"
            hud_color = (0, 165, 255)
        elif decision in ("roi_water_prediction", "suspected_waterlogging"):
            det_status = "Suspected waterlogging - review original" if not has_custom_roi else "Road ROI water prediction - review original"
            hud_color = (0, 165, 255)
        elif water_pixels > 0:
            det_status = "Possible surface water - unverified"
            hud_color = (0, 165, 255)
        else:
            det_status = "No significant water detected"
            hud_color = (0, 255, 0)

        hud_text = f"WATERNET (LinkNet-B4): {coverage_pct:.1f}% | PROB: {mean_prob:.2f} | {inference_ms:.0f}ms"
        cv2.rectangle(annotated, (10, 10), (w - 10, 48), (20, 20, 20), -1)
        cv2.putText(annotated, hud_text, (20, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.65, hud_color, 2)

        # Encode preview frames to JPEG base64
        _, orig_encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        _, annot_encoded = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 80])

        orig_b64 = base64.b64encode(orig_encoded.tobytes()).decode("ascii")
        annot_b64 = base64.b64encode(annot_encoded.tobytes()).decode("ascii")

        # Save test evidence snapshot (isolated test folder only, no DB writes)
        saved_test_path = None
        now_ts = time.time()
        if save_test_evidence and coverage_pct >= 5.0:
            last_save = self._last_test_save_time.get(camera_key, 0.0)
            if now_ts - last_save >= evidence_cooldown_seconds:
                test_out_dir = self.base_dir / "data" / "flood_test_outputs" / datetime.now().strftime("%Y%m%d")
                test_out_dir.mkdir(parents=True, exist_ok=True)
                time_str = datetime.now().strftime("%H%M%S")
                safe_cam = camera_key.replace(".", "_").replace("/", "_")
                orig_file = test_out_dir / f"{safe_cam}_{time_str}_waternet_orig.jpg"
                annot_file = test_out_dir / f"{safe_cam}_{time_str}_waternet_annot.jpg"
                cv2.imwrite(str(orig_file), frame)
                cv2.imwrite(str(annot_file), annotated)
                self._last_test_save_time[camera_key] = now_ts
                saved_test_path = f"data/flood_test_outputs/{datetime.now().strftime('%Y%m%d')}/{annot_file.name}"
                log.info("Saved WaterNet test snapshot for %s: %s", camera_key, saved_test_path)

        return {
            "status": det_status,
            "camera_key": camera_key,
            "camera_name": camera.get("camera_name", camera_key),
            "area_name": camera.get("area_name", ""),
            "has_roi": has_custom_roi,
            "model_name": "V-FloodNet WaterNet (LinkNet-B4)",
            "predicted_class": "water" if water_pixels > 0 else "none",
            "confidence": round(mean_prob, 4),
            "water_coverage_pct": coverage_pct,
            "water_pixels": water_pixels,
            "total_roi_pixels": total_roi_pixels,
            "inference_duration_ms": round(inference_ms, 1),
            "processed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "saved_evidence_path": saved_test_path,
            "orig_image_b64": orig_b64,
            "annot_image_b64": annot_b64,
        }
