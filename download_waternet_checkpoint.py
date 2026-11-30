"""
Download official V-FloodNet WaterNet checkpoint (link_efficientb4_model.pth)
Directly extracts from remote records.zip using HTTP range requests or streaming.
"""

import os
import sys
import io
import urllib.request
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
RECORDS_DIR = BASE_DIR / "records"
TARGET_MODEL = RECORDS_DIR / "link_efficientb4_model.pth"

ZIP_URL = "https://huggingface.co/xmlyqing00/V-FloodNet/resolve/main/records.zip"
TOTAL_SIZE = 803205769


class RemoteZip(io.RawIOBase):
    def __init__(self, url, size):
        self.url = url
        self.size = size
        self.pos = 0

    def seek(self, offset, whence=io.SEEK_SET):
        if whence == io.SEEK_SET:
            self.pos = offset
        elif whence == io.SEEK_CUR:
            self.pos += offset
        elif whence == io.SEEK_END:
            self.pos = self.size + offset
        return self.pos

    def tell(self):
        return self.pos

    def read(self, size=-1):
        if size == -1 or self.pos + size > self.size:
            size = self.size - self.pos
        if size <= 0:
            return b""
        end_pos = min(self.pos + size - 1, self.size - 1)
        req = urllib.request.Request(
            self.url,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Range": f"bytes={self.pos}-{end_pos}"
            }
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
        self.pos += len(data)
        return data


def download_waternet_checkpoint():
    if TARGET_MODEL.exists() and TARGET_MODEL.stat().st_size > 70000000:
        print(f"[+] Checkpoint already exists at {TARGET_MODEL} (size: {TARGET_MODEL.stat().st_size} bytes)")
        return

    RECORDS_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[*] Accessing remote archive: {ZIP_URL}...")
    rz = RemoteZip(ZIP_URL, TOTAL_SIZE)
    with zipfile.ZipFile(rz) as zf:
        entry_name = "records/link_efficientb4_model.pth"
        print(f"[*] Extracting {entry_name} directly to {TARGET_MODEL}...")
        with zf.open(entry_name) as src, open(TARGET_MODEL, "wb") as dst:
            chunk_size = 1024 * 1024  # 1MB
            total_copied = 0
            while True:
                chunk = src.read(chunk_size)
                if not chunk:
                    break
                dst.write(chunk)
                total_copied += len(chunk)
                print(f"\r[*] Downloaded: {total_copied / (1024*1024):.2f} MB / 68.95 MB", end="", flush=True)

    print(f"\n[+] Successfully saved {TARGET_MODEL} (size: {TARGET_MODEL.stat().st_size} bytes)")


if __name__ == "__main__":
    download_waternet_checkpoint()
