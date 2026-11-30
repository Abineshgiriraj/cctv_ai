import cv2
from ultralytics import YOLO

url = "rtsp://admin:@scent321@192.168.0.241:554/cam/realmonitor?channel=1&subtype=1"
cap = cv2.VideoCapture(url)
ret, frame = cap.read()
cap.release()

if ret:
    cv2.imwrite("cctv_garbage_test.jpg", frame)
    model = YOLO("models/garbage.pt")
    results = model("cctv_garbage_test.jpg", conf=0.05)
    print("Classes:", model.names)
    for r in results:
        boxes = r.boxes
        print(f"Number of detections: {len(boxes)}")
        for box in boxes:
            cls = int(box.cls[0])
            conf = float(box.conf[0])
            xyxy = box.xyxy[0].tolist()
            print(f"Class: {model.names[cls]} ({cls}), Confidence: {conf:.4f}, Box: {xyxy}")
else:
    print("Failed to capture frame")
