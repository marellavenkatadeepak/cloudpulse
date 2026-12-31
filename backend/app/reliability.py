"""Tenant-scoped service maps and incident workbooks."""
import json
import re
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, Text
from sqlalchemy.orm import Session

from . import changes, diagnosis
from .db import Base, Incident, Monitor, MonitorCheck, User, utcnow


class Mapping(Base):
    __tablename__ = "service_maps"
    monitor_id = Column(Integer, primary_key=True)
    data = Column(Text, nullable=False)


class Workbook(Base):
    __tablename__ = "incident_workbooks"
    incident_id = Column(Integer, primary_key=True)
    monitor_id = Column(Integer, nullable=False, index=True)
    data = Column(Text, nullable=False)


class Config(BaseModel):
    repo: str = Field(default="", max_length=150)
    path: str = Field(default="", max_length=180)
    depends: list[int] = Field(default_factory=list, max_length=40)


class Feedback(BaseModel):
    label: str
    instructions: str = Field(min_length=5, max_length=3000)


def cleanup(db, mid):
    db.query(Mapping).filter_by(monitor_id=mid).delete()
    db.query(Workbook).filter_by(monitor_id=mid).delete()
    for row in db.query(Mapping).join(Monitor, Monitor.id == Mapping.monitor_id).filter(
            Monitor.user_id == db.get(Monitor, mid).user_id):
        data = json.loads(row.data)
        if mid in data["depends"]:
            data["depends"].remove(mid)
            row.data = json.dumps(data)


def owned(db, user):
    return {m.id: m for m in db.query(Monitor).filter_by(user_id=user.id)}


def lookup(db, user, iid):
    incident = db.query(Incident).join(Monitor, Incident.monitor_id == Monitor.id).filter(
        Monitor.user_id == user.id, Incident.id == iid).first()
    if not incident:
        raise HTTPException(404, "Incident not found")
    return incident


def history(db, ids):
    return [json.loads(r.data) for r in db.query(Workbook).filter(
        Workbook.monitor_id.in_(list(ids))).order_by(Workbook.incident_id.desc()).limit(100)]


def generate(mid, name, iid, cause, start, failures, samples, affected, deps, change, memory, status):
    observed = cause.split("received HTTP ")[-1]
    obs = " ".join([observed] + [str(s["code"]) for s in samples if not s["ok"] and s["code"]][:4])
    if deps:
        obs += " dependency downstream cascade"
    approved = [r for r in memory if r.get("approved") and r["id"] != iid]
    label, check, recover = diagnosis.classify(obs, [(r["label"], r["observation"]) for r in approved])
    prior = next((r for r in approved if r["label"] == label), None)
    commit = next(iter(change["commits"]), None)
    review = change["review"]
    evidence = [f"{failures} failed check(s) · {cause}", "Potential callers affected: " + (", ".join(affected) or "none mapped")]
    if deps:
        evidence.append("Dependencies with overlapping incidents: " + ", ".join(deps))
    if commit:
        evidence.append(f"{change['repo']} · {commit['sha'][:8]} at {commit['when']} · {commit['title']}")
    if review:
        evidence.append(f"CodeLens scanned {review['lines']} added lines and flagged {review['total']} issue(s).")
        evidence.extend(f"{f['path']}:{f['line']} — {f['title']}" for f in review["findings"][:4])
    steps = [check]
    if deps:
        steps.append("Check " + ", ".join(deps) + " independently before rolling back the caller.")
    if commit:
        steps.append(f"Compare deployed revision with {commit['sha'][:8]}. Reproduce the failure on both sides of the change.")
    if review:
        steps.extend(dict.fromkeys(f["advice"] for f in review["findings"][:3]))
    steps.extend([recover, "Run two new checks and confirm recovery of this service and its callers."])
    runbook = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
    report = "\n".join([f"# {name} · {status} at investigation", f"Started {changes.iso(start)}",
                        f"Working hypothesis: {label}. Timing alone cannot establish causation.",
                        "", "## Evidence", *["- " + e for e in evidence + change["gaps"]],
                        "", "## Response plan", runbook])
    return dict(id=iid, monitor=mid, name=name, label=label, observation=obs, generated=changes.iso(utcnow()),
                evidence=evidence, samples=samples, change=change, report=report, runbook=runbook,
                prior={"id": prior["id"], "runbook": prior["runbook"]} if prior else None, approved=False)


def install(app, get_db, current, limit, audit):
    @app.get("/api/sre")
    def workspace(user: User = Depends(current), db: Session = Depends(get_db)):
        ids = owned(db, user)
        maps = {m.monitor_id: json.loads(m.data) for m in db.query(Mapping).filter(Mapping.monitor_id.in_(list(ids)))}
        recent = history(db, ids)
        return {"maps": maps, "labels": list(diagnosis.PLAYBOOKS), "books": [
            {k: r[k] for k in ("id", "monitor", "name", "label", "approved", "generated")} for r in recent]}

    @app.post("/api/sre/map/{mid}")
    def save(mid: int, cfg: Config, user: User = Depends(current), db: Session = Depends(get_db)):
        ids = owned(db, user)
        if mid not in ids or mid in cfg.depends or not set(cfg.depends).issubset(ids):
            raise HTTPException(400, "Select other monitors in your workspace.")
        if cfg.repo and (not re.fullmatch(r"[\w-]+/[\w.-]+", cfg.repo, re.ASCII) or cfg.repo.split("/")[1] in (".", "..")):
            raise HTTPException(400, "Use owner/repository for a public GitHub repository.")
        if cfg.path and (not cfg.repo or cfg.path.startswith("/") or ".." in cfg.path):
            raise HTTPException(400, "Use a relative path within the repository.")
        cfg.depends = sorted(set(cfg.depends))
        db.merge(Mapping(monitor_id=mid, data=json.dumps(cfg.model_dump())))
        db.commit()
        return cfg

    @app.post("/api/sre/demo")
    def demo(user: User = Depends(current)):
        limit(user)
        start = datetime(2026, 12, 30, 17, 49)
        return generate(0, "Checkout · synthetic", 0, "Received HTTP 503", start, 2,
                        [{"time": changes.iso(start + timedelta(minutes=i)), "ok": i < 0,
                          "code": 200 if i < 0 else 503, "ms": 110+i*20} for i in (-1, 0, 1)],
                        ["Storefront"], [], changes.correlate(changes.DEMO, start), [], "replay")

    @app.get("/api/sre/books/{iid}")
    def get(iid: int, user: User = Depends(current), db: Session = Depends(get_db)):
        lookup(db, user, iid)
        row = db.get(Workbook, iid)
        if not row:
            raise HTTPException(404, "Run an investigation first.")
        return json.loads(row.data)

    @app.post("/api/sre/investigate/{iid}")
    def investigate(iid: int, user: User = Depends(current), db: Session = Depends(get_db)):
        incident = lookup(db, user, iid)
        limit(user)
        ids = owned(db, user)
        mid, start = incident.monitor_id, incident.started_at
        maps = {m.monitor_id: json.loads(m.data) for m in db.query(Mapping).filter(Mapping.monitor_id.in_(list(ids)))}
        cfg = maps.get(mid, Config().model_dump())
        affected = {mid}
        while True:
            before = len(affected)
            affected.update(k for k, v in maps.items() if affected.intersection(v["depends"]))
            if len(affected) == before:
                break
        deps = {r.monitor_id for r in db.query(Incident).filter(
            Incident.monitor_id.in_(set(cfg["depends"]).intersection(ids)),
            Incident.started_at <= start + timedelta(minutes=2),
            (Incident.resolved_at.is_(None)) | (Incident.resolved_at >= start))}
        checks = db.query(MonitorCheck).filter(
            MonitorCheck.monitor_id == mid, MonitorCheck.checked_at >= start - timedelta(minutes=10),
            MonitorCheck.checked_at <= start + timedelta(minutes=30)).order_by(MonitorCheck.checked_at).limit(50)
        samples = [dict(time=changes.iso(c.checked_at), code=c.status_code, ok=bool(c.ok), ms=c.response_ms) for c in checks]
        args = (mid, ids[mid].name, iid, incident.cause, start, incident.failure_count, samples,
                [ids[k].name for k in sorted(affected - {mid})], [ids[k].name for k in sorted(deps)])
        status = incident.status
        uid = user.id
        db.commit()  # release connection while external services respond
        change = changes.correlate(cfg["repo"], start, cfg["path"])
        if not samples:
            change["gaps"].append("No retained checks around incident start.")
        if not db.query(Monitor).filter_by(id=mid, user_id=uid).first() or not db.get(Incident, iid):
            raise HTTPException(404, "Monitor or incident removed.")
        data = generate(*args, change, history(db, [mid]), status)
        old = db.get(Workbook, iid)
        if old:
            saved = json.loads(old.data)
            if saved["approved"]:
                for k in ("approved", "label", "runbook"):
                    data[k] = saved[k]
        db.merge(Workbook(incident_id=iid, monitor_id=mid, data=json.dumps(data)))
        db.commit()
        audit(db, user, "sre.investigated", str(iid))
        return data

    @app.post("/api/sre/books/{iid}")
    def approve(iid: int, edit: Feedback, user: User = Depends(current), db: Session = Depends(get_db)):
        data = get(iid, user, db)
        if edit.label not in diagnosis.PLAYBOOKS or len(edit.instructions.strip()) < 5:
            raise HTTPException(400, "Choose a diagnosis and provide recovery steps.")
        data.update(label=edit.label, approved=True, runbook=edit.instructions.strip())
        row = db.get(Workbook, iid)
        row.data = json.dumps(data)
        db.commit()
        audit(db, user, "sre.runbook_approved", str(iid))
        return data
