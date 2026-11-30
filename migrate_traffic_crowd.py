import pymysql
import os
from config import Config

def migrate():
    print(f"Connecting to MySQL {Config.DB_HOST}:{Config.DB_PORT} db={Config.DB_NAME}...")
    conn = pymysql.connect(
        host=Config.DB_HOST,
        port=Config.DB_PORT,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        database=Config.DB_NAME,
        autocommit=True
    )
    sql_path = os.path.join(os.path.dirname(__file__), "database", "schema_traffic_crowd.sql")
    with open(sql_path, "r", encoding="utf-8") as f:
        sql = f.read()

    # Split statements
    statements = [s.strip() for s in sql.split(";") if s.strip()]
    with conn.cursor() as cur:
        for stmt in statements:
            print("Executing:", stmt.splitlines()[0][:60] + "...")
            cur.execute(stmt)
        cur.execute("SHOW TABLES")
        tables = [r[0] for r in cur.fetchall()]
        print("Updated tables list in cctv_ai:", tables)
    conn.close()
    print("Traffic and Crowd tables successfully migrated!")

if __name__ == "__main__":
    migrate()
