"""Read-only GD6.3 viewer, separate from the active GD6.2 session."""
import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

from dashboard.live import BASE, cameras, committed, index, snapshot

app = FastAPI(docs_url=None, redoc_url=None)
app.get("/", response_class=HTMLResponse)(index)


def trial():
    path = Path(os.environ.get("GD63_RUN", BASE / "gd63/run1")).resolve()
    if not path.is_relative_to(BASE.resolve()) or not (path / "report.json").is_file():
        raise HTTPException(404, "Missing verified GD6.3 run")
    info = json.loads((path / "report.json").read_bytes())
    if not info["session"].startswith("gd63-"):
        raise HTTPException(400, "Invalid session")
    return path, dict(session=info["session"], phase="done", start=info["start_tick"],
                      count=7, ticks=info["stop_tick"] - info["start_tick"])


@app.get("/live")
def view():
    path, meta = trial()
    return dict(snapshot(meta, path, cameras(), *committed(meta)), recovery=True)


@app.get("/image/{session}/{cam}/{tick}")
def photo(session: str, cam: str, tick: int):
    path, meta = trial()
    if session != meta["session"] or cam not in {c["name"] for c in cameras()}:
        raise HTTPException(404)
    image = path / "worker/live" / f"{cam}-{tick}.jpg"
    if not image.is_file():
        raise HTTPException(404)
    return FileResponse(image)
