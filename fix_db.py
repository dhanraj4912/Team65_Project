# fix_db.py
import sqlite3, os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
db_path = os.path.join(BASE_DIR, "voicecare.db")

if not os.path.exists(db_path):
    print("❌ voicecare.db not found. Server will create it fresh on next start.")
    exit(0)

conn = sqlite3.connect(db_path)
cursor = conn.cursor()

cursor.execute("PRAGMA table_info(insurance_records)")
existing_cols = {row[1] for row in cursor.fetchall()}
print(f"Existing columns: {existing_cols}\n")

migrations = [
    ("rejection_reason", "TEXT"),
    ("status",           "TEXT DEFAULT 'pending'"),
    ("is_active",        "INTEGER DEFAULT 0"),
    ("premium_amount",   "REAL"),
    ("created_at",       "DATETIME DEFAULT CURRENT_TIMESTAMP"),
    ("insurance_id",     "TEXT"),
    ("plan_name",        "TEXT"),
    ("covers_hospitalization", "INTEGER DEFAULT 1"),
    ("covers_outpatient",      "INTEGER DEFAULT 0"),
]

for col_name, col_def in migrations:
    if col_name not in existing_cols:
        cursor.execute(f"ALTER TABLE insurance_records ADD COLUMN {col_name} {col_def}")
        print(f"✅ Added: {col_name}")
    else:
        print(f"⏭  Already exists: {col_name}")

conn.commit()
conn.close()
print("\n✅ Done! Restart your FastAPI server.")