import os
import glob
from ultralytics import YOLO

def main():
    model_path = os.path.join("models", "littercam_yolov9c.pt")
    old_model_path = os.path.join("models", "garbage.pt")
    
    if not os.path.exists(model_path):
        print(f"Error: Model not found at {model_path}")
        return

    import torch
    
    # Patch torch.load to bypass weights_only=True in PyTorch 2.6+
    original_load = torch.load
    def custom_load(*args, **kwargs):
        if 'weights_only' in kwargs:
            del kwargs['weights_only']
        return original_load(*args, weights_only=False, **kwargs)
    torch.load = custom_load
    
    print("Loading new model via torch.hub...")
    model = torch.hub.load('WongKinYiu/yolov9', 'custom', model_path, force_reload=True)
    
    print("\nModel Classes:")
    for cls_id, cls_name in model.names.items():
        print(f"  {cls_id}: {cls_name}")
        
    old_model = None
    if os.path.exists(old_model_path):
        print("\nLoading old model for comparison...")
        old_model = YOLO(old_model_path)

    images = glob.glob(r"data\evidence\garbage\*.jpg")
    images = images[-10:] # get last 10 images
    
    if not images:
        print("\nNo test images found in data/evidence/garbage/")
        return
        
    print("\nRunning inference on test images...")
    for img_path in images:
        print(f"\nIMAGE: {os.path.basename(img_path)}")
        
        # New model
        results = model(img_path)
        found_new = False
        print("  New model (LitterCam):")
        # torch.hub returns an object where results.xyxy[0] is the detections
        detections = results.xyxy[0].cpu().numpy()
        for det in detections:
            x1, y1, x2, y2, conf, cls_id = det
            cls_name = model.names[int(cls_id)]
            if conf > 0.35:
                print(f"    {cls_name} {conf:.2f}")
                found_new = True
        if not found_new:
            print("    No garbage detected")
            
        # Old model
        if old_model:
            old_results = old_model(img_path, verbose=False)
            found_old = False
            print("  Old model (garbage.pt):")
            for box in old_results[0].boxes:
                cls_name = old_model.names[int(box.cls[0].item())]
                conf = float(box.conf[0].item())
                if conf > 0.45:
                    print(f"    {cls_name} {conf:.2f}")
                    found_old = True
            if not found_old:
                print("    No garbage detected")

if __name__ == "__main__":
    main()
