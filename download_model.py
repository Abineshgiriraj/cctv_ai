import urllib.request
import os

url = 'https://huggingface.co/aryanshh/littercam-yolov9c/resolve/main/best.pt'
out_path = 'models/littercam_yolov9c.pt'

req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
try:
    with urllib.request.urlopen(req) as response:
        with open(out_path, 'wb') as out_file:
            # write in chunks
            while True:
                chunk = response.read(8192)
                if not chunk:
                    break
                out_file.write(chunk)
    print('Downloaded successfully')
except Exception as e:
    print('Error:', e)
