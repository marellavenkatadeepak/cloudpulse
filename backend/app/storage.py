import sqlite3
from contextlib import contextmanager
from .config import DATABASE_PATH
@contextmanager
def connection():
    db = sqlite3.connect(DATABASE_PATH)
    db.row_factory = sqlite3.Row
    try:
        yield db
        db.commit()
    finally:
        db.close()
def init_db():
    with connection() as db:
        db.execute('CREATE TABLE IF NOT EXISTS snapshots (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT NOT NULL, cpu REAL NOT NULL, memory REAL NOT NULL, disk REAL NOT NULL, network_sent REAL NOT NULL, network_recv REAL NOT NULL, uptime_seconds REAL NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS alerts (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT NOT NULL, severity TEXT NOT NULL, metric TEXT NOT NULL, message TEXT NOT NULL, resolved INTEGER DEFAULT 0)')
        db.execute('CREATE TABLE IF NOT EXISTS anomalies (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT NOT NULL, metric TEXT NOT NULL, value REAL NOT NULL, reason TEXT NOT NULL)')
