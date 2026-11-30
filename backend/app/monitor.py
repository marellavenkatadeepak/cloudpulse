from datetime import datetime, timezone
import psutil, time
_BOOT_TIME = psutil.boot_time()
def collect_metrics():
    net = psutil.net_io_counters()
    disk = psutil.disk_usage('/')
    return {'timestamp': datetime.now(timezone.utc).isoformat(), 'cpu': psutil.cpu_percent(interval=0.15), 'memory': psutil.virtual_memory().percent, 'disk': disk.percent, 'network_sent': round(net.bytes_sent / (1024*1024), 3), 'network_recv': round(net.bytes_recv / (1024*1024), 3), 'uptime_seconds': max(0, time.time()-_BOOT_TIME)}
