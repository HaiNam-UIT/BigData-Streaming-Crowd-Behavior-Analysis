"""Evaluate CAM02 recovery with frozen GD4.3 ownership and disjoint time blocks."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

import numpy as np
import pandas as pd

from evaluation.audit_overlap import audit as audit_overlap
from spatial.matching import match_pairs
from evaluation.check_ownership import fit, project, reference, score, totals
from evaluation.plaza_footpoints import OUT, TICKS
from spatial.overlap import PlazaMap
from spatial.ownership import Ownership
from spatial.plaza import CAMERAS, ROOT
from spatial.recovery import LAG, PRIMARY, SECONDARY, OverlapRecovery, Recovery

RUN = ROOT / "artifacts/runs/gd43_recovery"


def calibrate(samples):
    residuals = []
    for truth, seen, points in samples:
        ref = truth[seen[PRIMARY] & seen[SECONDARY]]
        detections = points[SECONDARY]
        for i, j, _ in match_pairs(detections, ref, 1.):
            residuals.append(ref[j] - detections[i])
    if len(residuals) < 50:
        raise ValueError("Insufficient calibration support")
    return OverlapRecovery(tuple(np.median(residuals, axis=0).round(4).tolist())), len(residuals)


def subset_counts(samples, radius):
    # Match globally first so an observation is never credited to two people.
    total = hits = duplicates = 0
    for truth, seen, groups in samples:
        visible = np.logical_or.reduce(list(seen.values()))
        ref = truth[visible]
        pair = (seen[PRIMARY] & seen[SECONDARY])[visible]
        total += int(pair.sum())
        points = np.concatenate([groups[c] for c in CAMERAS])
        hits += sum(int(pair[j]) for _, j, _ in match_pairs(points, ref, radius))
        ids = [j for g in groups.values() for _, j, _ in match_pairs(g, ref, radius) if pair[j]]
        duplicates += len(ids) - len(set(ids))
    return dict(reference=total, matched=hits, missed=total-hits,
                recall=round(hits/total, 5) if total else None, extra_views=duplicates)


def evaluate(samples, owner, recovery):
    history, original, fused, audit = {}, [], [], []
    changes = {"improved": 0, "same": 0, "worse": 0}
    residual = {"cam02_only": 0, "cam06_only": 0, "both": 0, "neither": 0}
    for t, (truth, seen, points) in samples:
        kept = {c: points[c][owner.select(c, points[c])] for c in CAMERAS}
        result, extra = recovery.fuse(owner, points, history, t)
        original.append((truth, seen, kept))
        fused.append((truth, seen, result))
        history = {t: points[SECONDARY]}
        visible = np.logical_or.reduce(list(seen.values()))
        ref = truth[visible]
        pair = (seen[SECONDARY] & seen[PRIMARY])[visible]
        xy = np.concatenate([result[c] for c in CAMERAS])
        delta = len(xy) - len(ref)
        gain = abs(delta-len(extra)) - abs(delta)
        changes["improved" if gain > 0 else "worse" if gain < 0 else "same"] += 1
        matches = {i: j for i, j, _ in match_pairs(xy, ref, .5)}
        start = sum(len(result[c]) for c in CAMERAS[:CAMERAS.index(SECONDARY)+1]) - len(extra)
        for i, (x, y) in enumerate(extra, start):
            j = matches.get(i)
            audit.append(dict(tick=t, x_m=x, y_m=y, matched=j is not None,
                              shared=bool(j is not None and pair[j])))
        # Proximity is diagnostic only. A nearby point might belong to another pedestrian.
        for j in set(np.flatnonzero(pair)) - set(matches.values()):
            a = np.any(np.linalg.norm(points[SECONDARY]+recovery.correction_m-ref[j], axis=1) <= .5)
            b = np.any(np.linalg.norm(points[PRIMARY]-ref[j], axis=1) <= .5)
            residual[("neither", "cam02_only", "cam06_only", "both")[int(a)+2*int(b)]] += 1
    report = dict(added=len(audit), count_error=changes, residual_nearby=residual,
                  unmatched_ticks=[row["tick"] for row in audit if not row["matched"]])
    for radius in (.5, 1.):
        report[str(radius)] = {
            stage: dict(plaza=score(rows, radius=radius), overlap=subset_counts(rows, radius))
            for stage, rows in (("before", original), ("after", fused))}
    report["per_camera"] = {}
    for c in CAMERAS:
        def view(rows):
            n = pred = hits = 0
            for truth, seen, pts in rows:
                ref = truth[seen[c]]
                n += len(ref)
                pred += len(pts[c])
                hits += len(match_pairs(pts[c], ref, .5))
            return totals(n, pred, hits)
        report["per_camera"][c] = dict(before=view(original), after=view(fused))
    return report, audit


def replay(ticks, owner, recovery, destination):
    history, rows = {}, []
    for t, points in ticks:
        row = {"tick": t, "complete": set(points) == set(CAMERAS)}
        if row["complete"]:
            fused, extra = recovery.fuse(owner, points, history, t)
            row.update({c: len(fused[c]) for c in CAMERAS})
            total = sum(row[c] for c in CAMERAS)
            row.update(before=total-len(extra), added=len(extra), after=total)
        rows.append(row)
        history.pop(t - LAG, None)
        if SECONDARY in points:
            history[t] = points[SECONDARY]
    df = pd.DataFrame(rows).convert_dtypes()
    df.to_parquet(destination, index=False)
    return dict(ticks=len(df), incomplete=df.loc[~df.complete, "tick"].tolist(),
                ticks_changed=int((df.added > 0).sum()),
                **{key: int(df[key].sum()) for key in ("before", "added", "after")})


def session(world, directory):
    meta = json.loads((directory / "report.json").read_bytes())
    groups = {}
    size = meta["ticks"]
    for cam in CAMERAS:
        df = pd.read_parquet(directory / f"{cam}.parquet",
                             columns=["tick", "camera_id", "session_id", "site_id", "x_m", "y_m",
                                      "projection", "zone_id"])
        if not (df.camera_id.eq(cam) & df.session_id.eq(world.session) & df.site_id.eq(world.site)
                & df.tick.between(0, size - 1)).all():
            raise ValueError(cam)
        df = df[df.zone_id.notna() & df.projection.eq("on_grid")].sort_values("tick", kind="stable")
        if len(df) != meta["cameras"][cam]["zone_on_grid"]:
            raise ValueError(f"Wrong row count for {cam}")
        pts = df[["x_m", "y_m"]].to_numpy(dtype=float)
        ends = np.bincount(df.tick, minlength=size).cumsum()
        groups[cam] = np.split(pts, ends[:-1])
        for tick in meta["cameras"][cam]["missing_ticks"]:
            groups[cam][tick] = None
    for t in range(size):
        yield t, {c: groups[c][t] for c in CAMERAS if groups[c][t] is not None}


def worker(world, path):
    grouped = {}
    with path.open(encoding="utf8") as stream:
        for line in stream:
            f = json.loads(line)
            c, t = f["camera_id"], f["tick"]
            group = grouped.setdefault(t, {})
            if (c in group or f["site_id"] != world.site or f["frame_status"] != "available"
                    or f["session_id"] != path.parents[1].name
                    or (f["frame_width"], f["frame_height"]) != world.cameras[c].size):
                raise ValueError((t, c))
            group[c] = project(world, c, [tr["bottom_center_xy"] for tr in f["tracks"]])
    if set(grouped) != set(range(4670, 4910)) or any(set(g) != set(CAMERAS) for g in grouped.values()):
        raise ValueError("Incomplete 7-camera replay")
    yield from sorted(grouped.items())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feet", type=Path, default=OUT / "feet.json")
    parser.add_argument("--annotations", type=Path, default=ROOT / "artifacts/runs/gd41/annotations_positions")
    parser.add_argument("--gd42", type=Path)
    parser.add_argument("--worker", type=Path, nargs="+")
    parser.add_argument("--baseline", action="store_true", help="Replay the original GD4.3 recovery")
    args = parser.parse_args()
    output = RUN if args.baseline else ROOT / "artifacts/runs/gd43_residual"
    output.mkdir(parents=True, exist_ok=True)
    world = PlazaMap()
    base = json.loads((ROOT / "docs/gd4-3.json").read_bytes())
    raw = json.loads(args.feet.read_bytes())
    cams = raw.pop("cameras")
    if (raw["sha256"] != base["sha256"] or set(cams) != set(CAMERAS)
            or any(set(map(int, frames)) != set(TICKS) for frames in cams.values())):
        raise ValueError("Unexpected detector or sample coverage")
    samples = [(*reference(world, args.annotations, t),
                {c: project(world, c, cams[c][str(t)]) for c in CAMERAS}) for t in TICKS]
    priority, _ = fit(samples[:200])
    if priority != base["priority"]:
        raise ValueError("Changed camera priority")
    owner = Ownership(world, priority)
    recovery, support = calibrate(samples[:200])
    if args.baseline:
        recovery = Recovery(recovery.correction_m)
    result = dict(**raw, config=asdict(recovery), lag_ticks=LAG, support=support, priority=priority)
    for key, part in (("calibration", slice(0, 200)), ("test", slice(200, 400))):
        metrics, audit = evaluate(zip(TICKS[part], samples[part], strict=True), owner, recovery)
        pd.DataFrame(audit, columns=["tick", "x_m", "y_m", "matched", "shared"]).to_csv(
            output / f"{key}.csv", index=False)
        result[key] = metrics
        print(key, metrics["added"], metrics["0.5"], flush=True)
    for key in ("0.5", "1.0"):
        if result["test"][key]["before"]["plaza"] != base["evaluation"][key]["after"]:
            raise ValueError("Cannot reproduce GD4.3 on the test split")
    if not args.baseline:
        previous = json.loads((ROOT / "docs/gd4-3-recovery.json").read_bytes())
        baseline, _ = evaluate(zip(TICKS[200:], samples[200:], strict=True), owner,
                               Recovery(recovery.correction_m))
        if baseline != previous["test"]:
            raise ValueError("Cannot reproduce original CAM02 recovery")
        labels = {t: json.loads((args.annotations / f"{t:08d}.json").read_bytes()) for t in TICKS[200:]}
        summary, misses, losses = audit_overlap(zip(TICKS[200:], samples[200:], strict=True),
                                                owner, recovery, labels)
        if (len(misses) != baseline["0.5"]["after"]["overlap"]["missed"]
                or len(losses) + sum(not r["recovered"] for r in misses)
                != result["test"]["0.5"]["after"]["overlap"]["missed"]):
            raise ValueError("Inconsistent overlap audit")
        result["vs_previous"] = dict(**summary, previous_at_05m=baseline["0.5"]["after"],
                                     previous_at_1m=baseline["1.0"]["after"])
        pd.DataFrame(misses).to_csv(output / "misses.csv", index=False)
        pd.DataFrame(losses, columns=["tick", "person_id", "x_m", "y_m", "old_camera", "old_m"]).to_csv(
            output / "losses.csv", index=False)
    if args.gd42:
        result["gd42"] = replay(session(world, args.gd42), owner, recovery, output / "gd42.parquet")
        if result["gd42"]["before"] != base["gd42"]["complete_total"]:
            raise ValueError("Session differs from GD4.3")
    if args.worker:
        result["worker"] = {path.parents[1].name: replay(worker(world, path), owner, recovery,
                            output / (path.parents[1].name + ".parquet")) for path in args.worker}
    (output / "report.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
