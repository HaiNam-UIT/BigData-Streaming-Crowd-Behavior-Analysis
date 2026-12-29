"""GD6.2 local live viewer. Join worker observations with committed Spark output."""
from copy import deepcopy
from functools import lru_cache
import json
from pathlib import Path
import re
import time
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from psycopg import Error as DatabaseError

from ai_service.config import REPO_ROOT, load_yaml
from storage.bootstrap import connect

BASE = REPO_ROOT / "artifacts/runs"
CURRENT = BASE / "gd62/current.json"
HERE = Path(__file__).parent
app = FastAPI(docs_url=None, redoc_url=None)


def announce(directory, info, phase):
    CURRENT.parent.mkdir(parents=True, exist_ok=True)
    tmp = CURRENT.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(path=directory.resolve().relative_to(BASE.resolve()).as_posix(),
                                   session=info["session"], phase=phase, start=info["start"],
                                   count=info["cameras"], ticks=info["ticks"])), encoding="utf8")
    tmp.replace(CURRENT)


def current():
    if not CURRENT.exists():
        raise HTTPException(404, "No active session")
    meta = json.loads(CURRENT.read_bytes())
    path = (BASE / meta["path"]).resolve()
    if (not path.is_relative_to(BASE.resolve()) or meta["session"] != path.name
            or not re.fullmatch(r"gd3bench-full-[137]-[a-f0-9]{10}", path.name)):
        raise HTTPException(400, "Invalid run")
    return meta, path


@lru_cache
def cameras():
    from dashboard.session import geometry
    sources = load_yaml(REPO_ROOT / "producer/video_sources.yaml")
    zones = {r["camera_id"]: r["zone_id"] for r in sources["cameras"]}
    return [dict(c, zone=zones[c["name"]], rows=[]) for c in geometry()]


def committed(meta):
    with connect() as conn:
        args = ("PLAZA_01", meta["session"])
        metrics = conn.execute("""SELECT camera_id, round(extract(epoch from window_end)*10)::int,
            frames_observed, frames_missing, person_count_avg FROM plaza.camera_metrics
            WHERE site_id=%s AND session_id=%s""", args).fetchall()
        hits = conn.execute("""SELECT camera_id,line_id,track_id,frame_id,direction
            FROM plaza.zone_crossings WHERE site_id=%s AND session_id=%s""", args).fetchall()
    return {(c, t): (n, missing, avg) for c, t, n, missing, avg in metrics}, set(hits)


def snapshot(meta, path, cams, metrics, hits):
    data = dict(session=meta["session"], phase=meta["phase"], cameras=deepcopy(cams),
                points={}, events=[], ticks=meta["start"] + meta["ticks"], live=True)
    profile_file = path / "worker/profile.json"
    if profile_file.is_file():
        profile = json.loads(profile_file.read_bytes())
        if profile.get("session") != meta["session"] or profile.get("counter") not in ("H", "E", "legacy"):
            raise ValueError("Incompatible worker profile")
        data["counter"] = profile["counter"]
        data["imgsz"] = profile["imgsz"]
    for start in range(meta["start"], data["ticks"]-119, 100):
        file = path / "worker/live" / f"{start}.json"
        if not file.exists() or any((c["name"], start+100) not in metrics for c in cams):
            break
        block = json.loads(file.read_bytes())
        if block["session"] != meta["session"] or set(block["rows"]) != {c["name"] for c in cams}:
            raise ValueError("Incompatible live window")
        if not all(tuple(h) in hits for h in block["hits"]):
            break
        for cam in data["cameras"]:
            name = cam["name"]
            row = block["rows"][name]
            n, missing, avg = metrics[name, start+100]
            if row["source_ticks"] != n or n + missing != 100 or row["start_tick"] != start:
                raise ValueError("Spark/worker discrepancy")
            row.update(camera_avg=avg, ready_ms=block["ready_ms"])
            cam["rows"].append(row)
        data["points"][start+99] = block["points"]
        data["events"][:0] = block["events"]
        data["threshold"] = block["threshold"]
    data["end"] = meta["start"] + 100*len(data["cameras"][0]["rows"])
    data["done"] = meta["phase"] == "done" and data["end"] + 120 > data["ticks"]
    return data


@app.get("/", response_class=HTMLResponse)
def index():
    html = (HERE / "plaza.html").read_text(encoding="utf8")
    return (html.replace("/*STYLE*/", (HERE / "plaza.css").read_text(encoding="utf8"))
            .replace("/*SESSION*/", "null")
            .replace("/*APP*/", (HERE / "plaza.js").read_text(encoding="utf8")))


@app.get("/live")
def live():
    meta, path = current()
    try:
        return snapshot(meta, path, cameras()[:meta["count"]], *committed(meta))
    except DatabaseError as exc:
        raise HTTPException(503, "PostgreSQL unavailable") from exc


@app.get("/image/{session}/{cam}/{tick}")
def image(session: str, cam: str, tick: int):
    meta, path = current()
    if session != meta["session"] or cam not in [c["name"] for c in cameras()[:meta["count"]]]:
        raise HTTPException(404)
    photo = path / "worker/live" / f"{cam}-{tick}.jpg"
    if not photo.is_file():
        raise HTTPException(404)
    return FileResponse(photo)


@app.post("/paint/{session}/{tick}")
def paint(session: str, tick: int, painted: int):
    # First browser acknowledgement only. Never rewrite a completed measurement.
    received = time.time_ns() // 1_000_000
    meta, path = current()
    if (meta["session"] != session or tick % 100 or not meta["start"] < tick <= meta["start"]+meta["ticks"]
            or not received-5000 <= painted <= received+5):
        raise HTTPException(400)
    block = path / "worker/live" / f"{tick-100}.json"
    if not block.exists() or painted < json.loads(block.read_bytes())["ready_ms"]:
        raise HTTPException(400)
    target = path / f"paint-{tick}.json"
    if not target.exists():
        tmp = path / f"{uuid4().hex}.tmp"
        tmp.write_text(json.dumps(dict(session=session, end=tick, painted=painted, received=received)))
        try:
            target.hardlink_to(tmp)
        except FileExistsError:
            pass
        finally:
            tmp.unlink()
    return {"ok": True}
