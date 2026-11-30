from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from datetime import datetime, timedelta, timezone
import httpx
from .config import CORS_ORIGINS, CPU_ALERT_THRESHOLD, MEMORY_ALERT_THRESHOLD, DISK_ALERT_THRESHOLD
from .monitor import collect_metrics
from .storage import init_db, connection
from .engine import persist_evaluation
from .schemas import Thresholds, ServiceCheckRequest
app = FastAPI(title='CloudPulse API', version='1.0.0', description='Infrastructure metrics, alerts and anomaly detection.')
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_credentials=True, allow_methods=['*'], allow_headers=['*'])
thresholds = {'cpu':CPU_ALERT_THRESHOLD,'memory':MEMORY_ALERT_THRESHOLD,'disk':DISK_ALERT_THRESHOLD}
@app.on_event('startup')
def startup(): init_db()
@app.get('/api/health')
def health(): return {'status':'healthy','service':'CloudPulse API'}
@app.get('/api/metrics/current')
def current_metrics():
    metrics=collect_metrics(); persist_evaluation(metrics,thresholds); return metrics
@app.get('/api/metrics/history')
def history(minutes:int=Query(60,ge=1,le=10080)):
    since=(datetime.now(timezone.utc)-timedelta(minutes=minutes)).isoformat()
    with connection() as db: rows=db.execute('SELECT timestamp,cpu,memory,disk,network_sent,network_recv,uptime_seconds FROM snapshots WHERE timestamp >= ? ORDER BY id ASC',(since,)).fetchall()
    return [dict(r) for r in rows]
@app.get('/api/alerts')
def alerts(limit:int=Query(50,ge=1,le=200)):
    with connection() as db: rows=db.execute('SELECT * FROM alerts ORDER BY id DESC LIMIT ?',(limit,)).fetchall()
    return [dict(r) for r in rows]
@app.get('/api/anomalies')
def anomalies(limit:int=Query(30,ge=1,le=200)):
    with connection() as db: rows=db.execute('SELECT * FROM anomalies ORDER BY id DESC LIMIT ?',(limit,)).fetchall()
    return [dict(r) for r in rows]
@app.post('/api/settings/thresholds')
def update_thresholds(value:Thresholds):
    thresholds.update(value.model_dump()); return {'message':'Thresholds updated','thresholds':thresholds}
@app.post('/api/services/check')
async def check_service(request:ServiceCheckRequest):
    try:
        async with httpx.AsyncClient(timeout=5,follow_redirects=True) as client: response=await client.get(str(request.url))
        return {'name':request.name,'url':str(request.url),'status':'up' if response.is_success else 'degraded','status_code':response.status_code,'response_ms':round(response.elapsed.total_seconds()*1000,2)}
    except httpx.HTTPError as exc: return {'name':request.name,'url':str(request.url),'status':'down','error':str(exc)}
@app.get('/metrics',include_in_schema=False)
def prometheus_metrics():
    m=collect_metrics(); body='\n'.join(['# HELP cloudpulse_cpu_percent CPU utilization percentage','# TYPE cloudpulse_cpu_percent gauge',f"cloudpulse_cpu_percent {m['cpu']}",'# HELP cloudpulse_memory_percent Memory utilization percentage','# TYPE cloudpulse_memory_percent gauge',f"cloudpulse_memory_percent {m['memory']}",'# HELP cloudpulse_disk_percent Disk utilization percentage','# TYPE cloudpulse_disk_percent gauge',f"cloudpulse_disk_percent {m['disk']}"])+'\n'
    return PlainTextResponse(body,media_type='text/plain; version=0.0.4')
