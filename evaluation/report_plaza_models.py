"""Summarise paired Plaza counts, provisional crossing quality and batch timing."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from evaluation.benchmark_plaza_models import CAMERAS, MODELS, OUT


def occupancy(group, pred="predicted", gt="ground_truth_occupancy"):
    err = group[pred] - group[gt]
    return dict(n=len(group), reference=int(group[gt].sum()), predicted=int(group[pred].sum()),
                mae=round(float(err.abs().mean()), 4), rmse=round(float((err**2).mean()**.5), 4),
                exact=int(err.eq(0).sum()), under=int(err.lt(0).sum()), over=int(err.gt(0).sum()))


def crossing(group):
    tp, fp, fn = [int(group[c].sum()) for c in ("TP", "FP", "FN")]

    def ratio(a, b):
        return round(a/b, 4) if b else None

    return dict(tp=tp, fp=fp, fn=fn, precision=ratio(tp, tp+fp), recall=ratio(tp, tp+fn),
                f1=ratio(2*tp, 2*tp+fp+fn))


def durations(group):
    if (len(group) != 90 or not group.frames.eq(7).all()
            or set(zip(group.repeat, group.batch)) != {(r, b) for r in (1, 2, 3) for b in range(30)}
            or not np.isfinite(group.elapsed_ms).all() or group.elapsed_ms.min() <= 0):
        raise ValueError("Expected three complete rounds of 30 seven-image batches")
    def fps(g):
        return round(float(1000*g.frames.sum()/g.elapsed_ms.sum()), 2)
    ms = group.elapsed_ms
    return dict(fps=fps(group), p50_ms=round(float(ms.median()), 2),
                p95_ms=round(float(ms.quantile(.95)), 2), peak_mib=float(group.peak_mib.max()),
                fps_by_round=[fps(part) for _, part in group.groupby("repeat")])


def summary(directory, with_speed=True, models=MODELS):
    result = {"inputs": json.loads((directory/"checks.json").read_text(encoding="utf8")), "models": {}}
    if with_speed:
        times = pd.read_csv(directory/"timings.csv")
    expected = None
    for model in models:
        sub = directory/model
        ph = pd.read_csv(sub/"photos.csv").sort_values(["camera_id", "tick"]).reset_index(drop=True)
        cr = pd.read_csv(sub/"crossing.csv")
        labels = ph.drop(columns=["raw", "predicted"])
        if expected is not None:
            pd.testing.assert_frame_equal(labels, expected)
        expected = labels
        if (len(ph) != 210 or ph.duplicated(["camera_id", "tick"]).any() or ph.isna().any().any()
                or ph.groupby("camera_id").size().to_dict() != dict.fromkeys(CAMERAS, 30)):
            raise ValueError("Missing or invalid photo predictions")
        item = dict(metadata=json.loads((sub/"model.json").read_text(encoding="utf8")))
        if with_speed:
            item["speed"] = {str(prec): durations(times[(times.model == model) & (times.precision == prec)])
                             for prec in (16, 32)}
        counts = {}
        for cam in ["ALL", *CAMERAS]:
            data = ph if cam == "ALL" else ph[ph.camera_id == cam]
            groups = dict(all=data, calibration=data[data.split == "calibration"], test=data[data.split == "test"],
                          dense=data[data.ground_truth_occupancy >= 10])
            counts[cam] = {key: dict(tracked=occupancy(g), raw=occupancy(g, "raw"),
                                     independent=occupancy(g, gt="review"))
                           for key, g in groups.items() if len(g)}
        item["counts"] = counts
        item["crossings"] = {}
        for cam, group in cr.groupby("camera_id"):
            item["crossings"][cam] = {
                key: {kind: crossing(g) for kind, g in part.groupby("line_type")}
                for key, part in (("all", group), ("test", group[group.split == "test"]),
                                  ("calibration", group[group.split == "calibration"]))}
        overall = item["crossings"]["ALL"]["all"]["ALL"]
        if overall["tp"] + overall["fn"] != 621 or counts["ALL"]["test"]["tracked"]["n"] != 115:
            raise ValueError("Unexpected ground truth version")
        print(model, {k: v["tracked"]["mae"] for k, v in counts["ALL"].items()}, overall)
        result["models"][model] = item
    return result


def tables(report):
    rows = []
    for model, item in report["models"].items():
        for cam, counts in item["counts"].items():
            for key, g in counts.items():
                row = dict(model=model, camera=cam, subset=key, **g["tracked"],
                           raw_mae=g["raw"]["mae"], review_mae=g["independent"]["mae"])
                if key != "dense":
                    row.update(item["crossings"][cam][key]["ALL"])
                rows.append(row)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    report = summary(args.out)
    (args.out/"summary.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf8")
    tables(report).to_csv(args.out/"comparison.csv", index=False)
