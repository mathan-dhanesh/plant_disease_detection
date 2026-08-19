import sqlite3
import os
import json
import sys

# Ensure UTF-8 output encoding for Windows terminal
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "leafscout.db")

def main():
    if not os.path.exists(DB_PATH):
        print(f"[-] Database file not found at: {DB_PATH}")
        return

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = [row['name'] for row in cur.fetchall() if not row['name'].startswith('sqlite_')]

    print("\n" + "=" * 70)
    print(f" LEAFSCOUT DATABASE VIEWER")
    print(f" Path: {DB_PATH}")
    print("=" * 70)

    for table in tables:
        cur.execute(f"PRAGMA table_info({table});")
        columns = [col['name'] for col in cur.fetchall()]

        cur.execute(f"SELECT * FROM {table};")
        rows = cur.fetchall()

        print(f"\n[+] TABLE: {table.upper()} (Total Records: {len(rows)})")
        print("-" * 70)
        print(f"  Columns: {' | '.join(columns)}")
        print("-" * 70)

        if not rows:
            print("  (No rows present)")
        else:
            for idx, row in enumerate(rows, 1):
                print(f"  [Record #{idx}]")
                r_dict = dict(row)
                for col in columns:
                    val = r_dict[col]
                    if col == 'detections_json' and val:
                        try:
                            parsed = json.loads(val)
                            formatted_json = json.dumps(parsed, indent=6)
                            print(f"    * {col}:")
                            print(f"{formatted_json}")
                            continue
                        except Exception:
                            pass
                    print(f"    * {col}: {val}")
                print("  " + "-" * 40)

    conn.close()
    print("=" * 70 + "\n")

if __name__ == "__main__":
    main()
