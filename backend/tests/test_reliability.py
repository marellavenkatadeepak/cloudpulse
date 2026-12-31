from app import changes, diagnosis
from app.db import SessionLocal, Incident, MonitorCheck
from conftest import auth_headers, register, create_monitor


def test_workbook(client, monkeypatch):
    monkeypatch.setattr("app.ssrf.validate_url", lambda url: None)
    h = auth_headers(register(client)["access_token"])
    a, b = [create_monitor(client, h, name=n)["id"] for n in ("Storefront", "Checkout")]
    path = "/api/sre/"
    assert client.post(path+f"map/{a}", headers=h, json={"depends":[a]}).status_code == 400
    assert client.post(path+f"map/{a}", headers=h, json={"depends":[b]}).status_code == 200
    assert client.post(path+f"map/{b}", headers=h, json={"repo":"org/demo"}).status_code == 200
    with SessionLocal() as db:
        db.add_all([Incident(monitor_id=b, cause="HTTP 503"), MonitorCheck(monitor_id=b, ok=0, status_code=503)])
        db.commit()
        iid = db.query(Incident).first().id
    monkeypatch.setattr(changes, "correlate", lambda repo, *args: {"repo":repo, "commits":[], "review":None, "gaps":[]})
    route = path+f"books/{iid}"
    book = client.post(path+f"investigate/{iid}", headers=h).json()
    assert "Storefront" in book["report"] and book["label"] == "Server failure"
    assert book["samples"][0]["code"] == 503 and book["change"]["repo"] == "org/demo"
    answer = {"label":"Server failure", "instructions":"Restore checkout and verify the health check."}
    assert client.post(route, headers=h, json=answer).json()["approved"]
    assert client.get(route, headers=h).json()["runbook"] == answer["instructions"]
    with SessionLocal() as db:
        incident = Incident(monitor_id=b, cause="HTTP 503")
        db.add(incident)
        db.commit()
        next_id = incident.id
    assert client.post(path+f"investigate/{next_id}", headers=h).json()["prior"]["id"] == iid
    other = auth_headers(register(client)["access_token"])
    assert client.get(route, headers=other).status_code == 404
    assert client.post(path+f"map/{a}", headers=other, json={"depends":[b]}).status_code == 400
    assert not client.get(path, headers=other).json()["books"]
    assert client.delete(f"/api/monitors/{b}", headers=h).status_code == 204
    clean = client.get(path, headers=h).json()
    assert not clean["books"] and not clean["maps"][str(a)]["depends"]


def test_evidence():
    for text, label in [("Timeout", "Slow response"), ("HTTP 429", "Capacity limit"),
                        ("HTTP 403", "Access policy"), ("unknown", "Insufficient evidence")]:
        assert diagnosis.classify(text, [])[0] == label
    assert changes.correlate("", None)["gaps"]
