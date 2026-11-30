from config import Config
from advanced_detection import AdvancedDetector
import cv2

def test():
    cfg = Config()
    import logging
    log = logging.getLogger("test")
    class MockStore:
        def record_garbage_event(self, **kwargs):
            print("DB INSERT:", kwargs)
            return 1
    det = AdvancedDetector(cfg, MockStore(), "test_session", log)
    frame = cv2.imread("cctv_garbage_test.jpg")
    print("Running detector on frame...")
    events = det._run_garbage_model({"camera_key": "test_cam"}, frame, exclude_boxes=[])
    print("Found events:", events)

if __name__ == "__main__":
    test()
