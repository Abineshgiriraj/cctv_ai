from ultralytics import YOLO

model = YOLO("models/garbage.pt")
print(model.names)
