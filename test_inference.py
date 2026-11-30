import cv2
import torch
import warnings
warnings.filterwarnings("ignore")

from config import Config
cfg = Config()

model_path = "models/littercam_yolov9c.pt"
print("Loading model...")
original_load = torch.load
def custom_load(*args, **kwargs):
    if 'weights_only' in kwargs:
        del kwargs['weights_only']
    return original_load(*args, weights_only=False, **kwargs)
torch.load = custom_load
model = torch.hub.load('WongKinYiu/yolov9', 'custom', model_path, force_reload=False)
torch.load = original_load

frame = cv2.imread("cctv_garbage_test.jpg")
print("Running inference...")
model.conf = cfg.GARBAGE_CONFIDENCE
results = model(frame, size=cfg.GARBAGE_IMGSZ)

print("Results:", results)
print("xyxy:", results.xyxy[0])
for det in results.xyxy[0].cpu().numpy():
    print(int(det[5]), float(det[4]), [int(v) for v in det[:4]])
