"""Offline regression tests; no checkpoint, database, or CCTV connections."""
import unittest
import numpy as np
from waternet_quality import filter_water, qualifies, render_water_outline, visibility_metrics, screening_decision


class WaterNetQualityTests(unittest.TestCase):
    def test_only_road_pixels_contribute(self):
        prob = np.full((100, 100), 0.95, dtype=np.float32)
        roi = np.zeros((100, 100), dtype=np.uint8)
        roi[50:, :] = 255
        prob[50:, :] = 0.1
        prob[60:80, 20:70] = 0.85
        mask, coverage, score = filter_water(prob, roi)
        self.assertEqual(coverage, 20.0)
        self.assertAlmostEqual(score, 0.85, places=5)
        self.assertFalse(mask[:50].any())

    def test_no_confidence_bypass(self):
        self.assertFalse(qualifies(90, 0.72, 15, 0.75, True))
        self.assertFalse(qualifies(90, 0.95, 15, 0.75, False))
        self.assertTrue(qualifies(25, 0.95, 15, 0.75, True))

    def test_noise_removed_and_unmasked_pixels_unchanged(self):
        prob = np.zeros((100, 100), dtype=np.float32)
        prob[1, 1] = 0.99
        prob[30:70, 30:70] = 0.9
        mask, _, _ = filter_water(prob, np.full((100, 100), 255, dtype=np.uint8))
        self.assertEqual(mask[1, 1], 0)
        frame = np.full((100, 100, 3), 100, dtype=np.uint8)
        out = render_water_outline(frame, mask)
        np.testing.assert_array_equal(out[0:20], frame[0:20])
        np.testing.assert_array_equal(frame, np.full_like(frame, 100))

    def test_full_frame_suspected_alert(self):
        self.assertEqual(screening_decision(25, 0.9, 15, 0.75, False), "suspected_waterlogging")
        self.assertEqual(screening_decision(25, 0.9, 15, 0.75, True), "roi_water_prediction")
        self.assertEqual(screening_decision(90, 0.6, 15, 0.75, False), "possible_surface_water")

    def test_poor_visibility_uniform_frame(self):
        self.assertTrue(visibility_metrics(np.full((240, 320, 3), 120, dtype=np.uint8))["poor_visibility"])

    def test_invalid_predictions_rejected(self):
        with self.assertRaises(ValueError):
            filter_water(np.full((20, 20), np.nan), np.ones((20, 20), dtype=np.uint8))


if __name__ == "__main__":
    unittest.main()
