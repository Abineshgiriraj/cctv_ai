import urllib.request, time

for i in range(30):
    try:
        print(urllib.request.urlopen('http://127.0.0.1:5000/analytics/report').read().decode())
        break
    except Exception:
        time.sleep(2)
