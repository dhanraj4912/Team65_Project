from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
import os
import sqlite3
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./voicecare.db")

engine = create_async_engine(DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def _sync_migrate():
    """Runs synchronously at startup to patch missing columns in SQLite."""
    db_path = DATABASE_URL.replace("sqlite+aiosqlite:///", "")
    if not os.path.exists(db_path):
        return  

    migrations = {
        "insurance_records": [
            ("rejection_reason", "TEXT"),
            ("status",           "TEXT DEFAULT 'pending'"),
            ("is_active",        "INTEGER DEFAULT 0"),
            ("premium_amount",   "REAL"),
            ("created_at",       "DATETIME"),
        ],
    }

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    for table, columns in migrations.items():
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
        if not cursor.fetchone():
            continue  

        cursor.execute(f"PRAGMA table_info({table})")
        existing = {row[1] for row in cursor.fetchall()}

        for col_name, col_def in columns:
            if col_name not in existing:
                cursor.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")
                print(f"[DB Migration] ✅ Added '{col_name}' to '{table}'")

    conn.commit()
    conn.close()


async def init_db():
    from models import patient, doctor, appointment, insurance_model

    _sync_migrate()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_db():
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()