"""Optional CAM07 zoom verification of simultaneous occluded crossings.

Use G's ordinary observations and a short pixel buffer. No labels, video
positions or track IDs are inputs to the decision rule.
"""
from collections import Counter, deque
from itertools import combinations
from math import sqrt
from statistics import median

from evaluation import task27_crossing as base
from evaluation import task27_occlusion as occ
from workers.plaza_e import Hit, MAX_LAG, POLICY, TARGET
from workers.plaza_focus import BIN
from workers.plaza_g import GroupFlow


# Zoom into the near-horizontal band around the upper end of the flow line.
HALF = 107
HEIGHT = 128
ZOOM_OFFSET = 1_500_000_000


class Zoom:
    """Reuse the same V7 model settings on a separate input shape."""
    def __init__(self):
        from workers.gpu_batch import LocalGPU
        self.gpu = LocalGPU([(640, 256)], 640)
        self.count = 0

    def __call__(self, t, left, crop):
        import cv2
        image = cv2.resize(crop, (640, 256))
        result, = self.gpu._predict([image])
        self.count += 1
        return [[t, left + (x + u) * HALF / 640, v / 2, y / 2, (u - x) * HALF / 320, q]
                for x, y, u, v, q, _ in result.boxes.data.cpu().tolist()]


def lane_fit(rows, line):
    """Fit signed perpendicular distance, in pixels per 100 ms."""
    points, _, _ = base._traces([r[:4] for r in rows], line)
    if len(points) < 4:
        return None
    mean = sum(r[0] for r in points) / len(points)
    d = sum(r[-1] for r in points) / len(points)
    v = sum((r[0]-mean)*(r[-1]-d) for r in points) / sum((r[0]-mean)**2 for r in points)
    if abs(v) < 1:
        return None
    error = sqrt(sum((r[-1]-d-v*(r[0]-mean))**2 for r in points) / len(points))
    return v, mean-d/v, error


def verify_three(samples, fits, line, height, top, lower, upper, track, log):
    """Demand three simultaneous, ordered boxes on both sides of the line.

    Each of the three columns must move coherently through the segment. Only
    a real detection can enter the normal crossing decision, never a point
    extrapolated by the fit. Recover hidden foot height at the sign change.
    """
    v = sum(a[0] for a in fits) / 2
    center = sum(a[1] for a in fits) / 2
    axis = line["x1"]
    thirds = []
    eligible = {}
    for t, batch in sorted(samples.items()):
        x0 = axis - v * (t-center)
        near = [r for r in batch if abs(r[1]-x0) <= .45*height
                and abs(r[3]-top) <= .12*height and .55*height <= r[2]-r[3] <= 1.25*height]
        eligible[t] = near
        if len(near) != 3:
            continue
        near = sorted(near, key=lambda r: r[1], reverse=v < 0)
        if any(abs(a[1]-b[1]) < max(.08*height, .33*min(a[4],b[4]))
               for a,b in zip(near, near[1:])):
            continue
        if all((a[1]-axis)*v > 0 for a in near) or all((a[1]-axis)*v < 0 for a in near):
            thirds.append(near)
    log["triplets"] = [[a[0], round(a[1],2), round(b[1],2), round(c[1],2)]
                       for a,b,c in thirds]
    if min(sum((row[0][1]-axis)*sign > 0 for row in thirds) for sign in (-1,1)) < 2:
        return "few_triplets", None
    models = [lane_fit(col, line) for col in zip(*thirds)]
    if any(not m or not .75 <= m[0]/v <= 1.25 or m[2] > .075*height for m in models):
        return "motion", None
    log["models"] = models
    if any(b[1]-a[1] < .75 or b[1]-a[1] > BIN for a,b in zip(models, models[1:])):
        return "overlap", None
    if any(abs(a[1]-b[1]) > 2 for a,b in zip(fits, models)):
        return "unrelated", None
    speed, when, _ = models[-1]
    # Keep only boxes closer to the trailing trajectory than to either peer.
    rows = []
    for t, near in eligible.items():
        if abs(t-when) > 12 or not near:
            continue
        expected = [axis - slope*(t-zero) for slope,zero,_ in models]
        r = min(near, key=lambda r: abs(r[1]-expected[-1]))
        gap = abs(r[1]-expected[-1])
        if gap <= .075*height and gap < min(abs(r[1]-x) for x in expected[:2]):
            rows.append(r)
    log["tail"] = [r[0] for r in rows]
    left = [r for r in rows if r[0] <= when-2 and lower <= r[2] <= upper]
    right = [r for r in rows if r[0] >= when+2 and lower <= r[2] <= upper]
    if min(len(left), len(right)) < 2:
        return "feet", None
    feet = [median(r[2] for r in part) for part in (left,right)]
    if abs(feet[0]-feet[1]) > .15*height:
        return "height", None
    foot = min(feet)
    observed = [r[:4] for r in rows]
    for r in observed:
        if abs(r[0]-when) <= 3 and r[2] < lower:
            r[2] = foot
    hits = [base.decide(pair, track, line, POLICY) for pair in base.candidates(observed, line)]
    good = [e for e in hits if e and lower <= e.y <= upper and abs(e.raw-when) <= 2]
    if len(good) != 1:
        return "unconfirmed", None
    e, = good
    return "confirmed", Hit(TARGET, track, e.direction, e.raw, e.frame, e.x, e.y, "zoom")


class ZoomFlow(GroupFlow):
    """Hold only the CAM07 patch. Reinspect it when two focus hits coincide."""
    def __init__(self, lines, detector):
        super().__init__(lines)
        self.detector = detector
        self.left = round(self.crop.target["x1"]) - HALF
        self.history = deque(maxlen=MAX_LAG+24)
        self.zoom_log = []
        self.zoom_stats = Counter()
        self.zoomed = []

    def remember(self, t, frame):
        if frame is not None:
            if frame.shape[:2] != (540,960):
                raise ValueError("Expected 960 x 540 camera frames")
            self.history.append((t, frame[:HEIGHT,self.left:self.left+2*HALF].copy()))

    def verify(self, t, pair, main, log):
        line = self.crop.target
        tracks = self.crop.tracks
        anchor = sum(e.raw for e in pair)/2
        fits = [occ.model([r for r in tracks[h.track] if abs(r[0]-anchor) <= 15],line)
                for h in pair]
        if any(not m for m in fits):
            return "short", None
        fits.sort(key=lambda m:m[1])
        a,b = fits
        height = min(a[4], b[4])
        if not (.75 <= a[0]/b[0] <= 1.33 and abs(a[1]-b[1]) <= BIN
                and abs(a[3]-b[3]) < .15*height and abs(a[4]-b[4]) < .2*height
                and max(a[2],b[2]) < .08*height):
            return "different_motion", None
        samples = {i:self.detector(i,self.left,img) for i,img in self.history if abs(i-anchor)<=12}
        log["views"] = len(samples)
        status, h = verify_three(samples, fits, line, height, (a[3]+b[3])/2, self.lower,
                                 self.upper, ZOOM_OFFSET+len(self.zoom_log)+1, log)
        if not h:
            return status, None
        if h.direction != pair[0].direction or not 0 <= t-h.frame <= MAX_LAG:
            return "late_or_direction", None
        if occ.screen(occ.frame_index(tracks), {e.track for e in pair}, line, h.raw, h.y) < 2:
            return "uncovered", None
        if any(e.direction == h.direction and abs(e.frame-h.frame) <= BIN and abs(e.y-h.y) <= 30
               for e in self.main+self.wait+self.recovered+self.zoomed):
            return "conflict", None
        if any(abs(raw-h.frame) <= BIN for raw in main.check_endpoint) or any(
                abs(raw-h.frame) <= BIN and main.possible_join(raw,ids) for raw,ids in main.check_join.items()):
            return "pending", None
        return "added", h

    def update(self, t, tracks, main, main_hits, end=False):
        events = super().update(t, tracks, main, main_hits, end)
        self.zoomed = [h for h in self.zoomed if t-h.frame <= MAX_LAG+2*BIN]
        if end:
            return events
        fresh = {h.track for h in events if h.mode == "focus"}
        for pair in combinations(self.accepted, 2) if fresh else ():
            first, last = pair
            if last.track not in fresh or last.direction != first.direction or last.frame-first.frame > BIN:
                continue
            if any(h not in pair and h.direction == last.direction and abs(h.frame-last.frame) <= BIN
                   for h in self.accepted):
                continue
            log = dict(tick=t, pair=[e.track for e in pair])
            status, h = self.verify(t, pair, main, log)
            self.zoom_stats[status] += 1
            self.zoom_log.append(dict(**log, status=status, event=vars(h) if h else None))
            if h:
                events.append(h)
                self.zoomed.append(h)
        return events
