import sqlite3
import os

DB_PATH = os.environ.get(
    "DATABASE_PATH",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "leafscout.db")
)


def get_db() -> sqlite3.Connection:
    parent = os.path.dirname(os.path.abspath(DB_PATH))
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create tables if they don't exist and run migrations."""
    conn = get_db()
    cur = conn.cursor()

    # Users table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            username         TEXT    UNIQUE NOT NULL,
            hashed_password  TEXT    NOT NULL,
            role             TEXT    DEFAULT 'user',
            created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Check and add role column if migrating older db
    cur.execute("PRAGMA table_info(users);")
    cols = [col["name"] for col in cur.fetchall()]
    if "role" not in cols:
        cur.execute("ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'user'")
        conn.commit()

    # Predictions history table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS predictions (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id          INTEGER,
            filename         TEXT,
            detections_count INTEGER,
            detections_json  TEXT,
            timestamp        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # Seed default admin account if not already present
    cur.execute("SELECT id FROM users WHERE username = 'admin'")
    if not cur.fetchone():
        # Precomputed bcrypt hash for 'admin123'
        admin_hash = "$2b$12$NnOya8B0muLfSi2UVWT.1egivbXq9V5qJuKDCZFbQZb/agN4P9eWi"
        cur.execute(
            "INSERT INTO users (username, hashed_password, role) VALUES (?, ?, ?)",
            ("admin", admin_hash, "admin")
        )
        print("🛡️ Default Admin account seeded: username 'admin', password 'admin123'")

    conn.commit()
    conn.close()
    print("✅ Database initialised at", DB_PATH)


def show_db():
    """Print all tables and rows in the database to terminal output."""
    import sys
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')

    init_db()
    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = [row['name'] for row in cur.fetchall() if not row['name'].startswith('sqlite_')]

    print("\n" + "=" * 60)
    print(f" [DB] DATABASE CONTENTS: {DB_PATH}")
    print("=" * 60)

    for table in tables:
        cur.execute(f"PRAGMA table_info({table});")
        columns = [col['name'] for col in cur.fetchall()]
        
        cur.execute(f"SELECT * FROM {table};")
        rows = cur.fetchall()
        
        print(f"\n📌 TABLE: [{table.upper()}]  ({len(rows)} rows)")
        print("-" * 60)
        print(f"Columns: {', '.join(columns)}")
        print("-" * 60)

        if not rows:
            print("  (No records found)")
        else:
            for idx, row in enumerate(rows, 1):
                row_dict = dict(row)
                print(f" Row {idx}:")
                for k, v in row_dict.items():
                    print(f"    • {k}: {v}")
                print()

    conn.close()
    print("=" * 60 + "\n")


if __name__ == "__main__":
    show_db()
