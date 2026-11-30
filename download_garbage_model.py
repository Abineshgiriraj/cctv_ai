import urllib.request
from pathlib import Path

MODELS_DIR = Path("D:/XAMPP/htdocs/test/cctv_ai/cctv_ai/models")
url = "https://huggingface.co/esapzoi/litter-detection-yolov8/resolve/main/best.pt"
destination = MODELS_DIR / "garbage.pt"

print("Downloading garbage model...")
request = urllib.request.Request(url, headers={"User-Agent": "CivicVision/1.0"})
with urllib.request.urlopen(request, timeout=120) as response, open(destination, "wb") as out:
    while True:
        chunk = response.read(1024 * 1024)
        if not chunk:
            break
        out.write(chunk)
print(f"Downloaded to {destination}")
