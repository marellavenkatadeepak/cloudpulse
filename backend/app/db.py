"""SQLAlchemy models and database bootstrap for CloudPulse."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text, create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import DATABASE_URL


def utcnow() -> datetime:
    """Naive UTC timestamp, which behaves consistently on SQLite and PostgreSQL."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), nullable=False, unique=True, index=True)
    display_name = Column(String(100), nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default="analyst")
    is_active = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    last_login_at = Column(DateTime, nullable=True)


class Monitor(Base):
    __tablename__ = "monitors"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    url = Column(String(2048), nullable=False)
    method = Column(String(10), nullable=False, default="GET")
    expected_status = Column(Integer, nullable=False, default=200)
    interval_seconds = Column(Integer, nullable=False, default=300)
    timeout_seconds = Column(Float, nullable=False, default=10)
    active = Column(Integer, nullable=False, default=1)
    consecutive_failures = Column(Integer, nullable=False, default=0)
    last_checked_at = Column(DateTime, nullable=True)
    last_ok = Column(Integer, nullable=True)
    last_status_code = Column(Integer, nullable=True)
    last_response_ms = Column(Float, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class MonitorCheck(Base):
    __tablename__ = "monitor_checks"
    id = Column(Integer, primary_key=True, index=True)
    monitor_id = Column(Integer, ForeignKey("monitors.id"), nullable=False, index=True)
    ok = Column(Integer, nullable=False)
    status_code = Column(Integer, nullable=True)
    response_ms = Column(Float, nullable=True)
    error = Column(Text, nullable=True)
    redirect_count = Column(Integer, nullable=False, default=0)
    final_url = Column(String(2048), nullable=True)
    triggered_by = Column(String(20), nullable=False, default="manual")
    checked_at = Column(DateTime, default=utcnow, nullable=False, index=True)


class Incident(Base):
    __tablename__ = "incidents"
    id = Column(Integer, primary_key=True, index=True)
    monitor_id = Column(Integer, ForeignKey("monitors.id"), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="open", index=True)
    cause = Column(Text, nullable=False)
    failure_count = Column(Integer, nullable=False, default=1)
    started_at = Column(DateTime, default=utcnow, nullable=False, index=True)
    resolved_at = Column(DateTime, nullable=True)


class LatencyAnomaly(Base):
    __tablename__ = "latency_anomalies"
    id = Column(Integer, primary_key=True, index=True)
    monitor_id = Column(Integer, ForeignKey("monitors.id"), nullable=False, index=True)
    value = Column(Float, nullable=False)
    baseline = Column(Float, nullable=False)
    zscore = Column(Float, nullable=False)
    reason = Column(Text, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False, index=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    action = Column(String(100), nullable=False)
    target = Column(String(2048), nullable=True)
    details = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False, index=True)


class HostSnapshot(Base):
    __tablename__ = "host_snapshots"
    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=utcnow, nullable=False, index=True)
    cpu = Column(Float, nullable=False)
    memory = Column(Float, nullable=False)
    disk = Column(Float, nullable=False)
    network_sent = Column(Float, nullable=False)
    network_recv = Column(Float, nullable=False)
    uptime_seconds = Column(Float, nullable=False)


def _ensure_columns() -> None:
    """Add newer nullable columns to databases created by earlier versions."""
    inspector = inspect(engine)
    additions = {
        "monitors": {
            "last_checked_at": "TIMESTAMP",
            "last_ok": "INTEGER",
            "last_status_code": "INTEGER",
            "last_response_ms": "FLOAT",
        }
    }
    for table, columns in additions.items():
        if not inspector.has_table(table):
            continue
        existing = {column["name"] for column in inspector.get_columns(table)}
        for name, column_type in columns.items():
            if name not in existing:
                with engine.begin() as connection:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {column_type}"))


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    _ensure_columns()
