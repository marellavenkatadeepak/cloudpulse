"""Environment-backed configuration for CloudPulse."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./cloudpulse.db")
# SQLAlchemy 2.1 defaults bare postgresql:// URLs to the psycopg v3 driver.
# This service ships psycopg2-binary, so make the driver explicit.
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql+psycopg2://" + DATABASE_URL[len("postgres://"):]
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = "postgresql+psycopg2://" + DATABASE_URL[len("postgresql://"):]

SECRET_KEY = os.getenv("CLOUDPULSE_SECRET_KEY", os.getenv("SECRET_KEY", "development-only-change-me"))
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "120"))

CORS_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]

REGISTRATION_ENABLED = os.getenv("CLOUDPULSE_REGISTRATION_ENABLED", "1") == "1"
ENABLE_HOST_METRICS = os.getenv("ENABLE_HOST_METRICS", "1") == "1"

FAILURE_THRESHOLD = max(1, int(os.getenv("FAILURE_THRESHOLD", "2")))
ANOMALY_MIN_SAMPLES = max(3, int(os.getenv("ANOMALY_MIN_SAMPLES", "8")))
ANOMALY_ZSCORE = float(os.getenv("ANOMALY_ZSCORE", "3"))
RETENTION_DAYS = max(1, int(os.getenv("RETENTION_DAYS", "30")))

CHECK_TIMEOUT_SECONDS = float(os.getenv("CHECK_TIMEOUT_SECONDS", "10"))
MAX_REDIRECTS = max(0, int(os.getenv("MAX_REDIRECTS", "3")))
DEFAULT_INTERVAL_SECONDS = int(os.getenv("DEFAULT_INTERVAL_SECONDS", "300"))
MAX_MONITORS_PER_USER = int(os.getenv("MAX_MONITORS_PER_USER", "20"))

RATE_LIMIT_AUTH = int(os.getenv("RATE_LIMIT_AUTH", "30"))
RATE_LIMIT_CHECKS = int(os.getenv("RATE_LIMIT_CHECKS", "60"))
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))

METRICS_TOKEN = os.getenv("METRICS_TOKEN", "")
CRON_SECRET = os.getenv("CRON_SECRET", "")
