from app.engine import evaluate, detect_anomalies
def test_threshold_alert_created():
    m={'timestamp':'now','cpu':96,'memory':30,'disk':20}; a=evaluate(m,{'cpu':85,'memory':90,'disk':90}); assert len(a)==1 and a[0]['metric']=='cpu' and a[0]['severity']=='critical'
def test_no_alert_under_threshold():
    m={'timestamp':'now','cpu':20,'memory':30,'disk':40}; assert evaluate(m,{'cpu':85,'memory':90,'disk':90})==[]
def test_anomaly_detected():
    result=detect_anomalies('cpu',95,[10,11,9,10,12,11,9,10,11]); assert result is not None and result['metric']=='cpu'
def test_insufficient_history_no_anomaly(): assert detect_anomalies('cpu',99,[10,11,9]) is None
def test_constant_history_no_division_error(): assert detect_anomalies('cpu',90,[10]*10) is None
