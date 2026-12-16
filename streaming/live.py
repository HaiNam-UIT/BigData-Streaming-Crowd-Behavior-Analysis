"""Causal GD4 + GD5 windows from current worker frames and confirmed crossings."""
from collections import Counter, defaultdict, deque
from datetime import datetime
import json
from time import time_ns
from types import SimpleNamespace

import joblib
import numpy as np
import sklearn

from ai_service.config import load_yaml
from spatial.overlap import PlazaMap
from spatial.ownership import Ownership
from spatial.plaza import CAMERAS, ROOT
from spatial.recovery import LAG, SECONDARY, OverlapRecovery
from streaming.rules import RuleState, Window, cluster_ticks
from training.train_gd54 import FEATURES, OUT, digest, make_features


def atomic(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, allow_nan=False, separators=(",", ":")), encoding="utf8")
    tmp.replace(path)


def now():
    return time_ns() // 1_000_000


class LiveWindows:
    def __init__(self, report, sources, directory):
        self.path = directory / "live"
        self.path.mkdir()
        self.names = tuple(sources)
        self.world = PlazaMap()
        frozen = json.loads((ROOT / "docs/gd4-3-residual.json").read_bytes())
        self.owner = Ownership(self.world, frozen["priority"])
        self.recovery = OverlapRecovery(**frozen["config"])
        self.history = {}
        self.cfg = load_yaml(ROOT / "configs/alert_rules.yaml")
        self.delay = self.cfg["replay"]["allowed_lateness_ticks"]
        self.session = report["session_id"]
        self.start = report["start_tick"]
        if self.start % 100 or not 0 < self.delay < 100:
            raise ValueError("Align session start to the 10 s grid")
        lines = load_yaml(ROOT / "configs/geometry.yaml")["lines"]
        self.states = {}
        self.zones = {}
        for c, src in sources.items():
            area = float((self.owner.grid == CAMERAS.index(c)+1).sum()) * self.world.step**2
            line = next(x["line_id"] for x in lines if x["camera_id"] == c and x["line_type"] == "flow")
            self.zones[c] = src.zone_id
            self.states[c] = RuleState(self.cfg, src.clock, report["site_id"], self.session,
                                       c, src.zone_id, line, area)
        meta = json.loads((OUT / "model.json").read_bytes())
        if (meta["features"] != FEATURES or meta["sklearn"] != sklearn.__version__
                or digest(OUT / "forest.joblib") != meta["model_sha256"]):
            raise ValueError("Check GD5.4 model and environment")
        self.model = joblib.load(OUT / "forest.joblib")
        self.threshold = meta["threshold"]
        self.context = {c: deque(maxlen=6) for c in sources}
        self.flag = dict.fromkeys(sources, False)
        self.bins = defaultdict(lambda: dict(points=defaultdict(list), seen=Counter(), valid=0,
                                             frame={}, dots=[], hits=[], confirmed=Counter()))

    def update(self, frames, records, cameras):
        t = frames[0]["tick"]
        start = t//100*100
        bucket = self.bins[start]
        views = {}
        for f in frames:
            c = f["camera_id"]
            if t != f["tick"] or f["session_id"] != self.session or c in views:
                raise ValueError("Unaligned views")
            if f["frame_status"] == "available":
                xy, valid, own, _ = self.world.project(c, [x["bottom_center_xy"] for x in f["tracks"]])
                views[c] = xy[valid & own]
                bucket["seen"][c] += 1
                if t % 100 == 99:
                    (self.path / f"{c}-{t}.jpg").write_bytes(cameras[c].latest)
                    bucket["frame"][c] = f["frame_id"]
        if set(views) == set(self.names):
            bucket["valid"] += 1
            if len(self.names) == 7:
                fused, _ = self.recovery.fuse(self.owner, views, self.history, t)
            else:
                # Keep only the permanent GD4 cells owned by the selected cameras.
                fused = {c: xy[self.owner.select(c, xy)] for c, xy in views.items()}
            xy = np.concatenate(list(fused.values()))
            for (x, y), code in zip(xy, self.owner.lookup(xy)):
                if code and CAMERAS[code-1] in self.states:
                    bucket["points"][CAMERAS[code-1]].append((t, x, y))
                    if t % 100 == 99:
                        bucket["dots"].append([round((y+9)*20, 1), round((x+3)*20, 1)])
        self.history.pop(t-LAG, None)
        if SECONDARY in views:
            self.history[t] = views[SECONDARY]
        for topic, r in records:
            if topic != "zone-crossings":
                continue
            c = r["camera_id"]
            clock = self.states[c].clock
            tick = round((datetime.fromisoformat(r["timestamp"])-clock.epoch).total_seconds()*clock.fps)
            original = tick//100*100
            if r["line_type"] == "flow":
                bucket["confirmed"][c] += 1
            if t < original + 100 + self.delay:
                self.bins[original]["hits"].append([c, r["line_id"], r["track_id"], r["frame_id"], r["direction"]])
        if t % 100 == self.delay-1 and start > self.start:
            self.finalize(start-100, self.bins.pop(start-100))

    def finalize(self, start, b):
        counts = Counter((h[0], h[-1]) for h in b["hits"])
        rows, events, features = {}, [], {}
        n = b["valid"]
        for c, state in self.states.items():
            pts = np.array(b["points"][c]).reshape(-1, 3)
            disks = cluster_ticks(pts[:, 0], pts[:, 1:], dict(self.cfg["gathering"], min_ticks=1))
            f, r = counts[c, "FORWARD"], counts[c, "REVERSE"]
            w = Window(start, len(pts)/max(1, n), f, r, disks, n, b["seen"][c])
            for event in state.update(start, w):
                e = event["evidence"]
                events.append(dict(cam=c, tick=start+100, emitted=start+100+self.delay,
                                   kind=event["alert_type"], value=e["value"], threshold=e["threshold"]))
            ctx = self.context[c]
            current = SimpleNamespace(occupancy=w.occupancy, forward=f, reverse=r,
                                      concentration=max(disks.values(), default=0)/100,
                                      confirmed=b["confirmed"][c])
            if n == 100:
                if len(ctx) == 6:
                    features[c] = make_features(current, ctx, state.area)
                ctx.append(current)
            else:
                ctx.clear()
            rows[c] = dict(start_tick=start, last=start+99, frame=b["frame"].get(c),
                           source_ticks=b["seen"][c], valid_ticks=n,
                           occupancy=w.occupancy if n == 100 else None,
                           density_m2=w.occupancy/state.area if n == 100 else None,
                           flow=f+r, IN=counts[c, "IN"], OUT=counts[c, "OUT"], FORWARD=f, REVERSE=r,
                           mean_1m=sum(x.occupancy for x in ctx)/6 if len(ctx)==6 else None,
                           flow_confirmed_1m=sum(x.confirmed for x in ctx) if len(ctx)==6 else None,
                           status="OK" if n == 100 else "NO_DATA", score=None, flag=False,
                           display_active="|".join(sorted(state.active)))
            if b["seen"][c] < 100:
                rows[c].update(flow=None, IN=None, OUT=None, FORWARD=None, REVERSE=None)
        if features:
            for c, score in zip(features, -self.model.score_samples(list(features.values()))):
                flag = bool(score > self.threshold)
                rows[c].update(score=float(score), flag=flag)
                if flag and not self.flag[c]:
                    events.append(dict(cam=c, tick=start+100, emitted=start+100+self.delay,
                                       kind="FOREST", value=float(score), threshold=self.threshold))
        self.flag = {c: row["flag"] for c, row in rows.items()}
        atomic(self.path / f"{start}.json", dict(session=self.session, rows=rows, events=events,
               threshold=self.threshold, points=b["dots"], hits=b["hits"], ready_ms=now()))
