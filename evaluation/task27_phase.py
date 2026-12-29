"""Experimental crossing timestamp on top of Task 27 C, in 10 fps clip ticks.

Only use geometry, the trajectory of this track and the existing C decision.
No label, clip duration, file name or camera identity is needed at inference.
Positive normal_y means movement across the line towards the image bottom.
"""
from dataclasses import dataclass
from math import hypot, isfinite
from statistics import median

if __package__:
    from . import task27_crossing as base
else:
    import task27_crossing as base


@dataclass(frozen=True)
class Phase:
    percent: int
    horizon: int
    receding: int
    window: int

    def __post_init__(self):
        if not (0 <= self.percent <= 25 and 8 <= self.horizon <= 16
                and 0 <= self.receding <= 3 and self.window in (1, 3, 5, 7)):
            raise ValueError("Unsupported phase parameters")


@dataclass(frozen=True)
class Profile:
    event: base.Event
    normal_y: float
    height: float
    # (ticks since sign change, distance in pixels into the new side)
    samples: tuple


@dataclass(frozen=True)
class Estimate:
    frame: int
    decided: int
    method: str


def profile(event, line, rows):
    if line["line_id"] != event.line or line["inside_side"] not in ("positive", "negative"):
        raise ValueError("Wrong line")
    directions = ("IN", "OUT") if line["line_type"] == "boundary" else ("FORWARD", "REVERSE")
    if event.direction not in directions:
        raise ValueError("Wrong direction")
    dx, dy = line["x2"] - line["x1"], line["y2"] - line["y1"]
    unit = (1 if line["inside_side"] == "positive" else -1) / hypot(dx, dy)
    if event.direction == directions[1]:
        unit = -unit
    history, samples = [], []
    for f, x, y, top in rows:
        dt = f - event.raw
        if dt < -6:
            continue
        if dt > 16:
            break
        if dt <= 0:
            history.append(y - top)
        if dt < 0:
            continue
        normal = ((y - line["y1"]) * dx - (x - line["x1"]) * dy) * unit
        if normal < 0 or (samples and dt - samples[-1][0] > 7):
            break
        samples.append((dt, normal))
    if not samples or samples[0][0] != 0 or not all(h > 0 and isfinite(h) for h in history):
        raise ValueError("Inconsistent crossing evidence")
    return Profile(event, dx * unit, median(history[-4:]), tuple(samples))


def estimate(row, policy, fallback=False):
    """Estimate an annotation time, separately from when it becomes knowable.

    A nearly vertical line keeps C's clock. For movement with a significant
    normal component up the image, limit trailing-filter delay. Going down,
    estimate clearance as a proportion of the person's observed height, projected
    onto the crossing normal. Fast tracks reach it sooner. Stop at reversal, a
    discontinuity, or the wait limit. Do not create a crossing at the limit.
    The wait limit affects only the timestamp of an already confirmed event.
    """
    e = row.event
    if row.normal_y < -0.2:
        limit = min(e.frame - e.raw, policy.receding)
        shift = max(dt for dt, _ in row.samples if dt <= limit)
        return Estimate(e.raw + shift, e.confirmed, "early")
    if row.normal_y < 0.2:
        return Estimate(e.frame, e.confirmed, "unchanged")
    target = row.normal_y * row.height * policy.percent / 100
    history = []
    latest = e.frame
    for dt, distance in row.samples:
        if dt > policy.horizon:
            break
        history = [(t, d) for t, d in history if dt - t < policy.window]
        history.append((dt, distance))
        frame = e.raw + dt
        latest = max(latest, frame)
        if frame >= e.frame and sum(d for _, d in history) >= target * len(history):
            return Estimate(frame, max(e.confirmed, frame), "clearance")
    # Conservative alternative keeps the original timestamp when the target
    # was not reached. Report both as a sensitivity check.
    return Estimate(e.frame if fallback else latest, max(e.confirmed, e.raw + policy.horizon),
                    "fallback" if fallback else "bounded")


def profiles(tracks, lines, counter_policy):
    by_id = {line["line_id"]: line for line in lines}
    lookup = {int(k): v for k, v in tracks.items()}
    events = base.count(base.prepare(lookup, lines), counter_policy)
    return [profile(e, by_id[e.line], lookup[e.track]) for e in events]
