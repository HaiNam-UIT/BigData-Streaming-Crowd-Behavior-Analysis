"""Bounded, event-time adapter for the frozen Task 27 E counter.

Only tracks already received from the worker are visible here. D applies to
both lines. E may only append events on the selected CAM07 flow line.
"""
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass

from evaluation import task27_crossing as base
from evaluation import task27_occlusion as occ
from evaluation import task27_phase as phase


POLICY = base.Policy(gap=6, dwell=2, band=4, smooth=7, guard="shrink")
PHASE = phase.Phase(percent=18, horizon=12, receding=1, window=7)
TARGET = "F_CAM07_01"
MAX_LAG = 19  # D can suppress an E candidate with raw+10 and 9 ticks of evidence.


@dataclass(frozen=True)
class Hit:
    line: str
    track: int
    direction: str
    raw: int
    frame: int
    x: float
    y: float
    mode: str
    other: int = 0


class PlazaE:
    def __init__(self, lines, fps):
        if fps != 10:
            raise ValueError("Plaza E requires synchronized 10 Hz tracks")
        self.lines = {ln.line_id: asdict(ln) for ln in lines}
        self.target = self.lines.get(TARGET)
        if self.target:
            occ.validate(self.target, {})
        self.tracks = defaultdict(list)
        self.prev = {}
        self.pending = defaultdict(list)
        self.check_endpoint = set()
        self.check_join = defaultdict(list)
        self.last = {}
        self.recent = []
        self.stats = Counter()
        self.tick = None
        self.closed = False

    def observe(self, t, track):
        tid = track["track_id"]
        x, y = track["bottom_center_xy"]
        x1, top, x2, _ = track["bbox_xyxy"]
        rows = self.tracks[tid]
        if self.target and (not rows or t - rows[-1][0] > POLICY.gap + 1):
            self.check_join[t].append(tid)
        rows.append([t, x, y, top, x2 - x1, track["confidence"]])
        for lid, ln in self.lines.items():
            dx, dy = ln["x2"]-ln["x1"], ln["y2"]-ln["y1"]
            d = dx*(y-ln["y1"]) - dy*(x-ln["x1"])
            if d*d < 1e-14*(dx*dx+dy*dy):
                continue
            key = (tid, lid)
            prior = self.prev.get(key)
            self.prev[key] = (t, d, y)
            if not prior or t-prior[0] > POLICY.gap+1 or prior[1]*d >= 0:
                continue
            # The frozen C decision needs up to nine following samples.
            self.pending[t].append(key)
            if lid == TARGET:
                cut = prior[2] + prior[1]/(prior[1]-d)*(y-prior[2])
                if ln["y1"] <= cut < ln["y1"] + .05*dy:
                    self.check_endpoint.add(t)

    def original(self, t, end):
        hits = []
        for raw in sorted(tuple(self.pending)):
            keep = []
            for tid, lid in self.pending[raw]:
                # A near-vertical CAM07 flow line keeps the original C clock.
                if not end and t-raw < (9 if lid == TARGET else PHASE.horizon):
                    keep.append((tid, lid))
                    continue
                if raw-self.last.get((tid, lid), raw-11) <= 10:
                    continue
                line = self.lines[lid]
                rows = [r[:4] for r in self.tracks[tid] if raw-9 <= r[0] <= raw+PHASE.horizon]
                cand = next((a for a in base.candidates(rows,line) if a[1][0][0] == raw), None)
                e = base.decide(cand,tid,line,POLICY) if cand else None
                if e is None:
                    continue
                estimate = phase.estimate(phase.profile(e,line,rows), PHASE)
                self.last[tid,lid] = raw
                hits.append(Hit(lid,tid,e.direction,raw,estimate.frame,e.x,e.y,"D"))
            if keep:
                self.pending[raw] = keep
            else:
                del self.pending[raw]
        return hits

    def possible_join(self, raw, starts):
        # A necessary condition of bridge(): eight observations on the new
        # ID and an extrapolated crossing within the six missing frames.
        for tid in starts:
            rows = [r for r in self.tracks[tid] if raw <= r[0] < raw+15]
            if len(rows) >= 8:
                # Stop at the first new break, exactly as pieces() does.
                for i in range(1,len(rows)):
                    if rows[i][0]-rows[i-1][0] > POLICY.gap+1:
                        rows = rows[:i]
                        break
                fit = occ.model(rows,self.target)
                if fit and raw-POLICY.gap-1 < fit[1] < raw:
                    return True
        return False

    def extra(self, t, end):
        line = self.target
        added = []
        self.recent = [e for e in self.recent if t-e.raw <= MAX_LAG+10]
        due = self.check_endpoint.union(self.check_join)
        for raw in sorted(due):
            if not end and t-raw < MAX_LAG:
                break
            starts = self.check_join.pop(raw, [])
            candidates = []
            if raw in self.check_endpoint:
                self.check_endpoint.remove(raw)
                single, _ = occ.supplement(self.tracks,line,self.recent,POLICY)
                candidates.extend(e for e in single if e.raw == raw)
            if self.possible_join(raw, starts):
                joined, _ = occ.bridge(self.tracks,line,self.recent+candidates,POLICY)
                candidates.extend(e for e in joined if e.raw == raw)
            for e in candidates:
                x = line["x1"]+(e.y-line["y1"])*(line["x2"]-line["x1"])/(line["y2"]-line["y1"])
                hit = Hit(TARGET,e.track,e.direction,e.raw,e.frame,round(x,3),e.y,e.mode,e.other)
                self.recent.append(hit)
                added.append(hit)
        return added

    def update(self, t, tracks, end=False):
        if self.closed or (self.tick is not None and t != self.tick+1):
            raise ValueError("E requires consecutive ticks and one final flush")
        self.tick = t
        self.closed = end
        for track in tracks:
            self.observe(t,track)
        hits = self.original(t,end)
        if self.target:
            self.recent.extend(e for e in hits if e.line == TARGET)
            hits.extend(self.extra(t,end))
        for hit in hits:
            if not hit.raw <= hit.frame <= t or t-hit.frame > MAX_LAG:
                raise RuntimeError("Invalid E event time")
            self.stats[hit.mode] += 1
        # Allow history for a 15-tick fit, a 7-tick break, accepted
        # duplicates and the pending latency. Evict even on empty ticks.
        cutoff = t-54
        for tid,rows in list(self.tracks.items()):
            if rows[0][0] < cutoff:
                del rows[0]
            if not rows:
                del self.tracks[tid]
                for lid in self.lines:
                    self.prev.pop((tid,lid),None)
                    self.last.pop((tid,lid),None)
        return sorted(hits,key=lambda e:(e.frame,e.line,e.direction,e.track))
