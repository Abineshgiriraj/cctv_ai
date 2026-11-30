import pymysql

def main():
    conn = pymysql.connect(
        host='127.0.0.1',
        user='root',
        password='',
        database='cctv_ai',
        autocommit=True
    )
    with conn.cursor() as cursor:
        print("Creating garbage_events table...")
        cursor.execute("CREATE TABLE IF NOT EXISTS garbage_events LIKE road_events")
        
        print("Deleting old garbage data from road_events...")
        cursor.execute("DELETE FROM road_events WHERE event_type='garbage'")
        print(f"Deleted {cursor.rowcount} old garbage events from road_events.")

if __name__ == "__main__":
    main()
