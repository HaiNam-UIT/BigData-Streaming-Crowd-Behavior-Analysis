"""Trace every missed overlap label and every regression on the shared GD4.3 split."""
from collections import Counter

import numpy as np

from spatial.matching import match_pairs
from spatial.plaza import CAMERAS
from spatial.recovery import LAG, PRIMARY, SECONDARY, Recovery


def nearest(xy, pt):
    if not len(xy):
        return None, np.inf
    d = np.linalg.norm(xy-pt, axis=1)
    i = int(d.argmin())
    return i, float(d[i])


def diagnose(owner, baseline, pts, kept, extra, prev, target):
    """Report the first blocking rule for the nearest corrected CAM02 observation."""
    raw = pts[SECONDARY]
    calibrated = raw + baseline.correction_m
    i, a = nearest(calibrated, target)
    _, b = nearest(pts[PRIMARY], target)
    group = ("neither", "cam02_only", "cam06_only", "both")[int(a <= .5)+2*int(b <= .5)]

    def metres(n):
        return round(n, 4) if np.isfinite(n) else None

    record = dict(group=group, cam02_m=metres(a), cam06_m=metres(b))
    if a > .5:
        return dict(**record, reason="no_cam02")
    source, adjusted = raw[i], calibrated[i]
    code = int(owner.lookup([source])[0])
    _, near = nearest(kept, adjusted)
    _, space = nearest(extra, adjusted)
    _, step = nearest(prev, source)
    if not baseline.eligible(owner, source[None])[0]:
        reason = {1: "owner_cam01", 2: "already_cam02"}.get(code, "outside_pair")
    elif not baseline.eligible(owner, adjusted[None])[0]:
        reason = "shifted_outside"
    elif near < baseline.clearance_m:
        reason = "near_retained"
    elif space < 1e-7:
        reason = "already_matched_elsewhere"
    elif space < baseline.spacing_m:
        reason = "near_addition"
    elif step > baseline.history_m:
        reason = "history_distance"
    else:
        reason = "history_used"
    return dict(**record, reason=reason, retained_m=metres(near), addition_m=metres(space),
                previous_m=metres(step))


def audit(samples, owner, recovery, annotations):
    baseline = Recovery(recovery.correction_m)
    history, rows, losses = {}, [], []
    transitions, count_error = Counter(), Counter()
    for tick, (truth, seen, pts) in samples:
        old, extra = baseline.fuse(owner, pts, history, tick)
        new, _ = recovery.fuse(owner, pts, history, tick)
        visible = np.logical_or.reduce(list(seen.values()))
        ref = truth[visible]
        pair = (seen[PRIMARY] & seen[SECONDARY])[visible]
        source_rows = np.flatnonzero(visible)
        kept = np.concatenate([pts[c][owner.select(c, pts[c])] for c in CAMERAS])
        prev = history.get(tick-LAG, np.empty((0, 2)))
        history = {tick: pts[SECONDARY]}

        def assignment(groups):
            xy = np.concatenate([groups[c] for c in CAMERAS])
            names = np.repeat(CAMERAS, [len(groups[c]) for c in CAMERAS])
            return {j: (str(names[i]), round(d, 4)) for i, j, d in match_pairs(xy, ref, .5)}, len(xy)

        before, n_old = assignment(old)
        after, n_new = assignment(new)
        diff = abs(n_new-len(ref))-abs(n_old-len(ref))
        count_error["better" if diff < 0 else "worse" if diff > 0 else "same"] += 1
        for j in range(len(ref)):
            if (j in before) != (j in after):
                transitions[("pair" if pair[j] else "other") + ("_gain" if j in after else "_loss")] += 1
            if not pair[j] or (j in before and j in after):
                continue
            person = annotations[tick][source_rows[j]]["personID"]
            row = dict(tick=tick, person_id=person, x_m=round(float(ref[j, 0]), 4),
                       y_m=round(float(ref[j, 1]), 4))
            if j in before:
                losses.append(dict(**row, old_camera=before[j][0], old_m=before[j][1]))
            else:
                detail = diagnose(owner, baseline, pts, kept, extra, prev, ref[j])
                cam, distance = after.get(j, (None, None))
                rows.append(dict(**row, **detail, recovered=j in after, new_camera=cam, new_m=distance))

    summary = {}
    for row in rows:
        entry = summary.setdefault(row["group"], {})
        values = entry.setdefault(row["reason"], {"missed": 0, "recovered": 0})
        values["missed"] += 1
        values["recovered"] += int(row["recovered"])
    return dict(transitions=dict(transitions), count_error=dict(count_error), reasons=summary), rows, losses
