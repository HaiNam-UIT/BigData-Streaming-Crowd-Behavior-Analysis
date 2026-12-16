"""Reproduce the GD4.3 overlap exceptions for WILDTRACK labels 86 and 1108."""
import argparse
from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import pandas as pd

from evaluation.check_ownership import project, reference, score
from evaluation.check_recovery import subset_counts
from evaluation.plaza_footpoints import TICKS
from spatial.matching import match_pairs
from spatial.overlap import PlazaMap
from spatial.ownership import Ownership
from spatial.plaza import CAMERAS, ROOT
from spatial.recovery import OverlapRecovery, PRIMARY, SECONDARY

TARGETS = (86, 1108)
RUN = ROOT / "artifacts/runs/gd43_residual"


def distances(pts, target):
    return np.linalg.norm(pts - target, axis=1)


def nearest(pts, target):
    d = distances(pts, target)
    return round(float(d.min()), 4) if len(d) else None


def diagnose(pts, ref, ids, j, matched):
    """Classify a miss by the number of *eligible* retained points before assignment."""
    if j in matched:
        raise ValueError("Expected an unmatched reference")
    d = distances(pts, ref[j])
    close = np.flatnonzero(d <= .5)
    if len(close):
        assigned = {i: k for k, i in matched.items()}
        occupants = [ids[assigned[i]] for i in close]
        return "occupied", "|".join(map(str, occupants))
    if np.any(d <= 1.):
        return "nearby", ""
    return "absent_1m", ""


def review(feet, annotations):
    cfg = json.loads((ROOT / "docs/gd4-3-residual.json").read_bytes())
    saved = json.loads(feet.read_bytes())
    if saved["sha256"] != cfg["sha256"] or set(saved["cameras"]) != set(CAMERAS):
        raise ValueError("Wrong checkpoint or camera list")
    world = PlazaMap()
    owner = Ownership(world, cfg["priority"])
    recovery = OverlapRecovery(**cfg["config"])
    history, rows, counts, missed = {}, [], [], []
    unshifted = replace(recovery, correction_m=(0., 0.))
    trials = {"current": [], "no_shift": []}
    eligible = {k: 0 for k in TARGETS}
    different_owner = uncovered = 0
    for t in TICKS[200:]:
        recs = json.loads((annotations / f"{t:08d}.json").read_bytes())
        truth, seen = reference(world, annotations, t)
        valid = np.logical_or.reduce(list(seen.values()))
        ref = truth[valid]
        shared = (seen[SECONDARY] & seen[PRIMARY])[valid]
        ids = np.array([r["personID"] for r in recs])[valid]
        raw = {c: project(world, c, saved["cameras"][c][str(t)]) for c in CAMERAS}
        groups, _ = recovery.fuse(owner, raw, history, t)
        control, _ = unshifted.fuse(owner, raw, history, t)
        trials["current"].append((truth, seen, groups))
        trials["no_shift"].append((truth, seen, control))
        for k in TARGETS:
            eligible[k] += int(np.count_nonzero(shared & (ids == k)))
        for c in CAMERAS:
            owners = owner.lookup(groups[c])
            different_owner += int(np.count_nonzero((owners != 0) & (owners != CAMERAS.index(c)+1)))
            uncovered += int(np.count_nonzero(owners == 0))
        history = {t: raw[SECONDARY]}
        pts = np.concatenate([groups[c] for c in CAMERAS])
        matched = {j: i for i, j, _ in match_pairs(pts, ref, .5)}
        relaxed = {j for _, j, _ in match_pairs(pts, ref, 1.)}
        missing = [j for j in np.flatnonzero(shared) if j not in matched]
        missed.extend((t, int(ids[j])) for j in missing)
        targets = [j for j in missing if ids[j] in TARGETS]
        if not targets:
            continue
        alt = np.concatenate([control[c] for c in CAMERAS])
        no_shift = {j for _, j, _ in match_pairs(alt, ref, .5)}
        # Compare each raw view against all its visible labels, not just these two.
        raw_ids = {}
        for c in CAMERAS:
            use = seen[c][valid]
            raw_ids[c] = {ids[use][j] for _, j, _ in match_pairs(raw[c], ref[use], .5)}
        cluster = np.isin(ids, [86, 1108, 92, 93])
        counts.append(dict(tick=t, truth=len(ref), predicted=len(pts), error=len(pts)-len(ref),
                           group_size=int(cluster.sum()),
                           group_hits=sum(j in matched for j in np.flatnonzero(cluster))))
        for j in targets:
            xy = ref[j]
            reason, occupants = diagnose(pts, ref, ids, j, matched)
            code = int(owner.lookup([xy])[0])
            cams = [c for c in CAMERAS if ids[j] in raw_ids[c]]
            best = raw[SECONDARY] + recovery.correction_m
            rows.append(dict(tick=t, person_id=int(ids[j]), x_m=round(xy[0], 4), y_m=round(xy[1], 4),
                             owner=CAMERAS[code-1] if code else "", reason=reason,
                             nearby_assigned_to=occupants, nearest_fused_m=nearest(pts, xy),
                             matched_1m=j in relaxed, matched_no_shift=j in no_shift, raw_matches="|".join(cams),
                             cam02_corrected_m=nearest(best, xy),
                             **{c+"_raw_m": nearest(raw[c], xy) for c in CAMERAS}))
    previous = pd.read_csv(ROOT / "docs/gd4-3-misses.csv")
    expected = set(previous.loc[~previous.recovered, ["tick", "person_id"]].itertuples(index=False, name=None))
    baseline = cfg["test"]["0.5"]["after"]
    if (len(missed) != baseline["overlap"]["missed"] or not expected.issubset(missed)
            or len(set(missed) - expected) != cfg["vs_previous"]["transitions"]["pair_loss"]):
        raise ValueError("Overlap misses differ from the GD4.3 baseline")
    summary = {name: dict(plaza=score(samples), overlap=subset_counts(samples, .5))
               for name, samples in trials.items()}
    if summary["current"] != baseline:
        raise ValueError("Cannot reproduce the frozen GD4.3 score")
    summary.update(shared_by_id=eligible, source_differs_from_cell=different_owner, uncovered=uncovered)
    return pd.DataFrame(rows), pd.DataFrame(counts), summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feet", type=Path, default=RUN / "feet.json")
    parser.add_argument("--annotations", type=Path, default=ROOT / "artifacts/runs/gd41/annotations_positions")
    parser.add_argument("--out", type=Path, default=RUN / "review40")
    args = parser.parse_args()
    rows, ticks, summary = review(args.feet, args.annotations)
    args.out.mkdir(parents=True, exist_ok=True)
    rows.to_csv(args.out / "cases.csv", index=False)
    ticks.to_csv(args.out / "ticks.csv", index=False)
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print(summary)
    print(pd.crosstab(rows.person_id, rows.reason))
    print(pd.crosstab(rows.person_id, rows.matched_1m))
    print(pd.crosstab(rows.person_id, rows.raw_matches))
    print(rows.groupby(["owner", "nearby_assigned_to"]).size())
    print(ticks.error.value_counts().sort_index(), ticks.error.abs().mean())


if __name__ == "__main__":
    main()
