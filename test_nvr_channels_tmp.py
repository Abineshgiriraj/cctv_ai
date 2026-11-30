import os
import cv2
from dotenv import load_dotenv

load_dotenv(".env")

username = os.getenv("RECORDER_CAMERA_USERNAME", "")
password = os.getenv("RECORDER_CAMERA_PASSWORD", "")
ip = "192.168.0.248"

for channel in [1, 25]:
    url = (
        f"rtsp://{username}:{password}@{ip}:554/"
        f"cam/realmonitor?channel={channel}&subtype=0"
    )

    print(f"Testing NVR2 channel {channel}...")

    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    opened = cap.isOpened()
    success, frame = cap.read()

    print(f"  Opened: {opened}")
    print(f"  Received frame: {success and frame is not None}")

    cap.release()