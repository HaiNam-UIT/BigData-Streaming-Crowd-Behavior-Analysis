"""Blind ten-minute recount. Compare frozen forecasts only after review."""
import argparse
from collections import defaultdict
import math
from pathlib import Path
import re
from statistics import mean

import yaml

from ai_service.preprocessing import ReplayTimeline
from evaluation.human_review import ROOT, META, digest, identify, indexed, number, report, rows, write

DEFAULT = ROOT / "artifacts/runs/task5_forecast_20261223_1615/results/predictions.csv"
SOURCE = ROOT / "producer/video_sources.yaml"
CAMS = tuple(f"CAM{i:02}" for i in range(1, 8))
METHODS = ("last_10s", "mean_60s", "ewma_60s", "moving_average", "arima", "lightgbm", "gru", "ensemble", "equal4", "gru_lightgbm")
COUNTS = ["person_ticks", "forward", "reverse"]
KEY = ["camera_id", "start_tick", "stop_tick", "start_frame", "stop_frame"]


def grid(cameras, start=14900):
    cfg = yaml.safe_load(SOURCE.read_text(encoding="utf8"))
    if not cameras or not set(cameras) <= set(CAMS) or len(set(cameras)) != len(cameras):
        raise ValueError("Expected distinct cameras CAM01–CAM07")
    for cam in cameras:
        clock = ReplayTimeline.from_config(cfg["timeline"], cam)
        for t in range(start, 20900, 100):
            first = clock.source_frame(t)
            if first is None or any(clock.source_frame(t+i) != first+i for i in range(100)):
                raise ValueError("Discontinuous video in review interval")
            yield dict(camera_id=cam, start_tick=t, stop_tick=t+100, start_frame=first, stop_frame=first+100)


def validate(data, start):
    def key(r):
        return r["camera_id"], number(r["start_tick"])
    expected = indexed(grid(sorted({r["camera_id"] for r in data}), start), key)
    actual = indexed(data, key)
    if expected.keys() != actual.keys():
        raise ValueError("Missing or unexpected 10 s windows")
    for k, src in expected.items():
        if any(str(actual[k][f]) != str(src[f]) for f in KEY):
            raise ValueError(f"Wrong frame bounds for {k}")
    return actual


def person_ticks(entry):
    """Integrate the reviewer's piecewise constant headcount over 100 frames."""
    prev, count, total = -1, 0, 0
    for part in entry.split(","):
        match = re.fullmatch(r"([0-9]+)\s*:\s*([0-9]+)", part.strip())
        if not match:
            raise ValueError("Expected frame:count")
        tick, new_count = map(int, match.groups())
        if tick <= prev or tick >= 100 or (prev == -1 and tick != 0):
            raise ValueError("Expected increasing frames starting at 0 and ending before 100")
        total += count * (tick - prev)
        prev, count = tick, new_count
    return total + count * (100 - prev)


def compare(data, predictions):
    labels = validate(data, 14900)
    values = {k: tuple(number(r[f]) for f in COUNTS) for k, r in labels.items()}
    for k, row in labels.items():
        if row.get("entry", "").strip() and person_ticks(row["entry"]) != values[k][0]:
            raise ValueError(f"Inconsistent entry and person_ticks for {k}")
    cameras = {k[0] for k in labels}
    errors, detail = defaultdict(list), []
    wanted = {(cam, t, m, s) for cam in cameras for m in (1, 3, 5)
              for t in range(17400, 20901-600*m, 100) for s in ("mean_occupancy", "flow_crossings")}
    for r in predictions:
        cam = r["camera_id"]
        if cam not in cameras or r["protocol"] != "v7" or r["split"] != "test":
            continue
        lo, hi, mins = (number(r[k]) for k in ("target_start_tick", "target_stop_tick", "minutes"))
        target = r["target"]
        key = cam, lo, mins, target
        if key not in wanted or hi != lo+600*mins or number(r["history_start_tick"]) != lo-600:
            raise ValueError(f"Unexpected or duplicate target {key}")
        wanted.remove(key)
        pieces = [values[cam, t] for t in range(lo, hi, 100)]
        truth = (sum(x for x, _, _ in pieces)/(hi-lo) if target == "mean_occupancy"
                 else sum(f+b for _, f, b in pieces))
        for model in METHODS:
            prediction = float(r[model])
            if not math.isfinite(prediction):
                raise ValueError("Non-finite prediction")
            error = prediction-truth
            for group in [cam, "ALL"]:
                errors[group, mins, target, model].append(error)
            detail.append(dict(camera_id=cam, start_tick=lo, stop_tick=hi, minutes=mins, target=target,
                               method=model, manual=truth, prediction=prediction, error=error))
    if wanted:
        raise ValueError(f"Missing {len(wanted)} forecast targets")
    scores = [dict(camera_id=cam, minutes=m, target=s, method=model, n=len(err),
                   mae=mean(map(abs, err)), rmse=math.sqrt(mean(x*x for x in err)), bias=mean(err))
              for (cam, m, s, model), err in sorted(errors.items())]
    return scores, detail


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--reviews", type=Path, nargs="+")
    p.add_argument("--predictions", type=Path, default=DEFAULT)
    args = p.parse_args()
    if not args.reviews:
        args.out.mkdir(parents=True, exist_ok=False)
        for cam in CAMS:
            write(args.out/f"{cam}.csv", grid([cam]), KEY+COUNTS+META)
        return
    data = [r for path in args.reviews for r in rows(path)]
    names = {cam: identify([r for r in data if r["camera_id"] == cam]) for cam in {r["camera_id"] for r in data}}
    if len({v[1] for v in names.values()}) != 1:
        raise ValueError("Mixed guideline versions")
    scores, detail = compare(data, rows(args.predictions))
    args.out.mkdir(parents=True, exist_ok=False)
    write(args.out/"scores.csv", scores)
    write(args.out/"errors.csv", detail)
    report(args.out/"coverage.json", dict(reviewers=names, windows=len(data), minutes_per_camera=10,
           start_tick=14900, stop_tick=20900, test_target_start=17400, prediction_sha256=digest(args.predictions),
           review_sha256=[digest(path) for path in args.reviews]))


if __name__ == "__main__":
    main()
