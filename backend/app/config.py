import os
from dotenv import load_dotenv
load_dotenv()
DATABASE_PATH = os.getenv('DATABASE_PATH', 'cloudpulse.db')
CPU_ALERT_THRESHOLD = float(os.getenv('CPU_ALERT_THRESHOLD', '85'))
MEMORY_ALERT_THRESHOLD = float(os.getenv('MEMORY_ALERT_THRESHOLD', '90'))
DISK_ALERT_THRESHOLD = float(os.getenv('DISK_ALERT_THRESHOLD', '90'))
CORS_ORIGINS = os.getenv('CORS_ORIGINS', 'http://localhost:5173').split(',')
