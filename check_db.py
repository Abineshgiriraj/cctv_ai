import pymysql
conn = pymysql.connect(host='127.0.0.1', user='root', db='cctv_ai')
cur = conn.cursor(pymysql.cursors.DictCursor)
cur.execute("SELECT id, camera_ip, event_type, model_label, confidence, captured_at, evidence_image FROM road_events WHERE event_type='garbage' ORDER BY id DESC LIMIT 5;")
for row in cur.fetchall():
    print(row)
