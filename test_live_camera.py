import cv2
import logging
from config import Config
from advanced_detection import AdvancedDetector
from analytics_store import TrafficStore

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("test_live")

camera = Config.CAMERAS[0] if Config.CAMERAS else None
if not camera:
    print("No camera found in config.")
    exit(1)

store = TrafficStore(Config.ANALYTICS_DB)
detector = AdvancedDetector(Config, store, "test_session", log)

from stream_server import rtsp_url
url = rtsp_url(camera)
print(f"Connecting to {url}")
cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
ret, frame = cap.read()
if not ret:
    print("Failed to capture frame from live camera.")
else:
    print("Captured frame. Running garbage detection...")
    events = detector._run_garbage_model(camera, frame, draw_frame=frame)
    if events:
        print("Garbage detected!")
        for e in events:
            print(e)
    else:
        print("No garbage detected in this frame.")
    cv2.imwrite("test_garbage_result.jpg", frame)
    print("Saved test_garbage_result.jpg")

cap.release()
