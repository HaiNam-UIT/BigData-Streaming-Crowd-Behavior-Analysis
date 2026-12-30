"""Score human labels on the isolated 10 s GD5 test grid only."""
import argparse
from collections import Counter
from pathlib import Path

from evaluation.human_review import ROOT, META, digest, identify, indexed, number, report, rows, write
from evaluation.manual_forecast import CAMS, KEY, grid, validate

FIELDS = ["density_spike", "gathering", "counterflow"]
DEFAULT = ROOT/"artifacts/runs/gd54/comparison.csv"


def binary(pairs):
    counts = Counter(pairs)
    tp, fp, fn, tn = [counts[p] for p in [(True, True), (False, True), (True, False), (False, False)]]
    return dict(tp=tp, fp=fp, fn=fn, tn=tn,
                precision=tp/(tp+fp) if tp+fp else None,
                recall=tp/(tp+fn) if tp+fn else None,
                f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None)


def compare(data, predictions):
    actual = validate(data, 17400)
    cameras = {k[0] for k in actual}
    selected = [r for r in predictions if r["camera_id"] in cameras and r["isolated"] == "True"
                and r["split"] == "test" and r["status"] == "scored"]
    by_key = indexed(selected, lambda r: (r["camera_id"], number(r["start_tick"])))
    if actual.keys() != by_key.keys():
        raise ValueError("Expected all isolated windows for the submitted cameras")
    detail = []
    for (cam, tick), label in sorted(actual.items()):
        values = {label[f] for f in FIELDS}
        if not values <= {"yes", "no", "uncertain"}:
            raise ValueError(f"Unreviewed label at {cam} {tick}")
        # A definite positive suffices for the union. Never code unknown as negative.
        target = True if "yes" in values else None if "uncertain" in values else False
        pred = by_key[cam, tick]
        if not {pred["rule_active"], pred["flag"]} <= {"True", "False"}:
            raise ValueError("Invalid prediction flags")
        rule, forest = pred["rule_active"] == "True", pred["flag"] == "True"
        detail.append(dict(camera_id=cam, start_tick=tick, target=target, rules=rule,
                           forest=forest, union=rule or forest))
    scored = [r for r in detail if r["target"] is not None]
    if not scored:
        raise ValueError("No resolved labels")
    metrics = [dict(camera_id=cam, method=method,
                    **binary((r["target"], r[method]) for r in scored
                             if cam == "ALL" or r["camera_id"] == cam))
               for cam in ["ALL", *sorted(cameras)] for method in ["rules", "forest", "union"]]
    return metrics, detail


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--reviews", type=Path, nargs="+")
    p.add_argument("--predictions", type=Path, default=DEFAULT)
    args = p.parse_args()
    if not args.reviews:
        args.out.mkdir(parents=True, exist_ok=False)
        for cam in CAMS:
            write(args.out/f"{cam}.csv", grid([cam], 17400), KEY+FIELDS+META)
        return
    data = [r for path in args.reviews for r in rows(path)]
    names = {c: identify([r for r in data if r["camera_id"] == c]) for c in {r["camera_id"] for r in data}}
    if len({v[1] for v in names.values()}) != 1:
        raise ValueError("Mixed guideline versions")
    metrics, detail = compare(data, rows(args.predictions))
    args.out.mkdir(parents=True, exist_ok=False)
    write(args.out/"scores.csv", metrics)
    write(args.out/"windows.csv", detail)
    report(args.out/"coverage.json", dict(reviewers=names, windows=len(detail),
           unresolved=sum(r["target"] is None for r in detail), positive=sum(r["target"] is True for r in detail),
           prediction_sha256=digest(args.predictions), review_sha256=[digest(p) for p in args.reviews]))


if __name__ == "__main__":
    main()
