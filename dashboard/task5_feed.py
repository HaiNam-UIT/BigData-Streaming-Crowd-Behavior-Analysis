"""Read committed GD6.2 snapshots without registering a browser paint or editing a run."""
from __future__ import annotations

from collections import Counter
import csv
from importlib.util import find_spec
import json
from pathlib import Path
from threading import Lock

from ai_service.config import load_yaml
from dashboard import live
from dashboard.session import RUNS, build
from dashboard.task5_engine import DIRECTIONS, Models
from producer.plaza_replay import SOURCES, session_sources
from workers.camera_events import build_counters


def replay(models: Models):
    payload = build()
    with (RUNS/"gd51/lines_10s.csv").open(encoding="utf-8-sig",newline="") as f:
        actual = {(r["camera_id"],int(r["start_tick"])):float(r["target_flow"]) if r["target_flow"] else None
                  for r in csv.DictReader(f)}
    models.annotate(payload["cameras"], replay=True)
    for cam in payload["cameras"]:
        for row in cam["rows"]:
            row["referenceFlow"] = actual[cam["name"],row["start_tick"]]
    return payload


class Confirmations:
    """Recreate counts at confirmation time by advancing the original worker counters."""
    def __init__(self, meta, directory, cameras):
        self.path = directory/"worker/frames.jsonl"
        self.names = [c["name"] for c in cameras]
        report = dict(site_id="PLAZA_01", session_id=meta["session"], cameras=self.names,
                      start_tick=meta["start"],stop_tick=meta["start"]+meta["ticks"])
        sources = session_sources(load_yaml(SOURCES),report)
        root = Path(find_spec("ultralytics").origin).parent
        buffer = load_yaml(root/"cfg/trackers/bytetrack.yaml")["track_buffer"]
        self.counters = build_counters(sources,report,dict.fromkeys(self.names,(960,540)),
                                       dict.fromkeys(self.names,buffer))
        self.tick = meta["start"]
        self.offset = 0

    def advance(self, start):
        if self.tick != start:
            raise ValueError("Discontinuous live data")
        counts = {name:Counter() for name in self.names}
        with self.path.open("rb") as f:
            f.seek(self.offset)
            for tick in range(start, start+100):
                seen = set()
                for _ in self.names:
                    line = f.readline()
                    if not line.endswith(b"\n"):
                        raise ValueError("The last tick is still being written")
                    frame = json.loads(line)
                    name = frame["camera_id"]
                    if frame["tick"] != tick or name in seen or name not in counts:
                        raise ValueError("Unaligned camera frames")
                    seen.add(name)
                    for topic, record in self.counters[name].update(frame):
                        if topic == "zone-crossings":
                            counts[name][record["direction"]] += 1
            self.offset = f.tell()
        self.tick += 100
        return {name:{k:counts[name][k] for k in DIRECTIONS} for name in self.names}


class Stream:
    """Keep a bounded session cache. Only process newly committed ten-second windows."""
    def __init__(self, models):
        self.models = models
        self.lock = Lock()
        self.session = None
        self.rows = None

    def extend(self, data, meta, directory):
        cams = data["cameras"]
        count = len(cams[0]["rows"])
        if not count:
            return data
        if self.session != data["session"] or self.rows is None or len(self.rows[0])>count:
            self.counters = Confirmations(meta, directory, cams)
            self.rows = [[] for _ in cams]
            self.session = data["session"]
        start = len(self.rows[0])
        try:
            for cam, saved in zip(cams,self.rows,strict=True):
                if len(cam["rows"])!=count or len(saved)!=start:
                    raise ValueError("Mismatched live cameras")
                cam["rows"][:start] = saved
            for i in range(start, count):
                actual = self.counters.advance(cams[0]["rows"][i]["start_tick"])
                for cam in cams:
                    row = cam["rows"][i]
                    row["confirmed"] = actual[cam["name"]]
                    row["referenceFlow"] = row["flow"]
                    if row.get("flow_confirmed_1m") is not None and i>=5:
                        series = cam["rows"][i-5:i+1]
                        check = sum(r["confirmed"][k] for r in series for k in ("FORWARD","REVERSE"))
                        if check != row["flow_confirmed_1m"]:
                            raise ValueError("Confirmation counts do not match the stream")
            if start < count:
                self.models.annotate(cams,replay=False,first=start)
            self.rows = [c["rows"] for c in cams]
        except Exception:
            self.session = self.rows = None
            raise
        return data

    def read(self):
        with self.lock:
            meta, directory = live.current()
            cams = live.cameras()[:meta["count"]]
            data = live.snapshot(meta, directory, cams, *live.committed(meta))
            return self.extend(data,meta,directory)
