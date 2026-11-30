import subprocess
import sys
import time
import urllib.request
import os

def kill_port_5000():
    try:
        # Use netstat to find PID on port 5000
        out = subprocess.check_output("netstat -ano | findstr :5000", shell=True, text=True)
        pids = set()
        for line in out.strip().splitlines():
            parts = line.split()
            if len(parts) >= 5 and "LISTENING" in parts:
                pids.add(parts[-1])
        for pid in pids:
            if pid and pid != "0":
                print(f"Terminating PID {pid} on port 5000...")
                subprocess.run(f"taskkill /F /PID {pid}", shell=True, capture_output=True)
        time.sleep(1.5)
    except Exception as e:
        print("kill_port_5000 note:", e)

def start_backend():
    kill_port_5000()
    venv_python = os.path.abspath(r".venv\Scripts\python.exe")
    server_script = os.path.abspath("stream_server_mysql.py")
    log_file = open("server.log", "w", encoding="utf-8")
    
    print(f"Launching {server_script} in background...")
    proc = subprocess.Popen(
        [venv_python, server_script],
        stdout=log_file,
        stderr=subprocess.STDOUT,
        cwd=os.path.dirname(server_script)
    )
    print(f"Started backend PID: {proc.pid}")
    
    # Wait for /health
    print("Waiting for http://127.0.0.1:5000/health...")
    for i in range(20):
        time.sleep(1)
        try:
            r = urllib.request.urlopen("http://127.0.0.1:5000/health", timeout=2)
            if r.status == 200:
                print("Backend started successfully and is responding to /health!")
                return True
        except Exception:
            pass
        print(f"Waiting ({i+1}/20)...")
    print("Backend failed to respond within 20s, check server.log")
    return False

if __name__ == "__main__":
    success = start_backend()
    sys.exit(0 if success else 1)
