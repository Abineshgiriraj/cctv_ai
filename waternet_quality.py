"""Shared post-processing for the existing WaterNet checkpoint (no training)."""
import cv2
import numpy as np


def filter_water(probability, roi_mask, pixel_threshold=0.70):
    """Compute coverage and mean score only on retained road-water pixels."""
    if probability.shape != roi_mask.shape:
        raise ValueError("Probability and ROI dimensions differ")
    if not np.isfinite(probability).all():
        raise ValueError("Non-finite model output")
    region = (roi_mask > 0)
    count = int(region.sum())
    if not count:
        raise ValueError("Empty road ROI")
    candidate = ((probability >= pixel_threshold) & region).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(candidate, connectivity=8)
    minimum = max(16, int(count * 0.001))
    keep = np.zeros(n, dtype=bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= minimum
    selected = keep[labels]
    mask = selected.astype(np.uint8) * 255
    coverage = 100.0 * int(selected.sum()) / count
    score = float(probability[selected].mean()) if selected.any() else 0.0
    return mask, round(coverage, 2), score


def qualifies(coverage, score, coverage_threshold, confidence_threshold, has_roi):
    return bool(has_roi and coverage >= coverage_threshold and score >= confidence_threshold)


def render_water_outline(frame, mask, alpha=0.15):
    """Preserve original pixels outside the mask; highlight only predicted water."""
    out = frame.copy()
    selected = mask > 0
    if selected.any():
        tint = np.array([255, 220, 0], dtype=np.float32)
        out[selected] = np.clip((1.0 - alpha) * frame[selected] + alpha * tint, 0, 255).astype(np.uint8)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(out, contours, -1, (255, 255, 0), 1)
    return out



def visibility_metrics(frame):
    """Conservative image quality heuristic, not a flood classifier."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    scale = min(1.0, 480.0 / max(gray.shape))
    if scale < 1.0:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    contrast = float(np.std(gray))
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    poor = (np.mean(gray < 12) > 0.98 or np.mean(gray > 245) > 0.98
            or (contrast < 18 and sharpness < 12))
    return {"poor_visibility": bool(poor), "contrast": round(contrast, 2),
            "sharpness": round(sharpness, 2)}


def screening_decision(coverage, score, coverage_threshold, confidence_threshold, has_roi):
    if coverage >= coverage_threshold and score >= confidence_threshold:
        return "roi_water_prediction" if has_roi else "suspected_waterlogging"
    return "possible_surface_water" if coverage > 0 else "no_significant_water"
