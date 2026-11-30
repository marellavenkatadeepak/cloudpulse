from datetime import datetime, timezone
from statistics import mean, pstdev
from .storage import connection
def evaluate(metrics, thresholds):
    found = []
    for key, limit in thresholds.items():
        value = metrics[key]
        if value >= limit:
            found.append({'timestamp': metrics['timestamp'], 'severity': 'critical' if value >= min(100, limit+10) else 'warning', 'metric': key, 'message': f'{key.upper()} usage is {value:.1f}% (threshold {limit:.1f}%).'})
    return found
def detect_anomalies(metric, value, history):
    if len(history) < 8: return None
    avg, deviation = mean(history), pstdev(history)
    if deviation < 0.01: return None
    score = abs(value-avg)/deviation
    if score >= 3:
        return {'timestamp': datetime.now(timezone.utc).isoformat(), 'metric': metric, 'value': round(value,2), 'reason': f'Value is {score:.1f} standard deviations from the recent average ({avg:.1f}).'}
    return None
def persist_evaluation(metrics, thresholds):
    anomalies = []
    with connection() as db:
        db.execute('INSERT INTO snapshots(timestamp,cpu,memory,disk,network_sent,network_recv,uptime_seconds) VALUES(?,?,?,?,?,?,?)', (metrics['timestamp'],metrics['cpu'],metrics['memory'],metrics['disk'],metrics['network_sent'],metrics['network_recv'],metrics['uptime_seconds']))
        alerts = evaluate(metrics, thresholds)
        for a in alerts:
            db.execute('INSERT INTO alerts(timestamp,severity,metric,message) VALUES(?,?,?,?)',(a['timestamp'],a['severity'],a['metric'],a['message']))
        for metric in ('cpu','memory','disk'):
            rows = db.execute(f'SELECT {metric} FROM snapshots ORDER BY id DESC LIMIT 30').fetchall()
            anomaly = detect_anomalies(metric, metrics[metric], [float(r[0]) for r in rows][1:])
            if anomaly:
                anomalies.append(anomaly)
                db.execute('INSERT INTO anomalies(timestamp,metric,value,reason) VALUES(?,?,?,?)',(anomaly['timestamp'],metric,anomaly['value'],anomaly['reason']))
    return alerts, anomalies
