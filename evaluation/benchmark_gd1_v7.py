"""Reproduce the GD1 detector comparison without overwriting the original benchmark."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil

import numpy as np
import pandas as pd

from evaluation.benchmark_plaza_models import CAMERAS, GT, OPTIONS, OUT, V7_MODELS, V7_RUN, run, weights
from evaluation.evaluate_plaza import read_labels
from evaluation.report_plaza_models import summary, tables
from evaluation.score_plaza_models import score
from evaluation.time_plaza_models import run as measure

DEFAULT = Path("artifacts/runs/plaza_gd1_v7")
BASELINES = V7_MODELS[:2]
CANDIDATE = V7_MODELS[-1]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check_dataset():
    photos, clips, labels = read_labels(GT, 10000, final_photos=True)
    if len(labels) != 621 or sum(clips.split == "test") != 7 or sum(photos.split == "test") != 115:
        raise ValueError("Expected GD1 with 621 crossing labels, 7 test clips and 115 test photos")
    meta = json.loads((V7_RUN / "test/metrics.json").read_bytes())
    lock = V7_RUN / "dataset/lock.json"
    if (digest(lock) != meta["lock_sha256"] or digest(weights(CANDIDATE)) != meta["weights"]["fine_tuned"]
            or digest(weights("yolo26n")) != meta["weights"]["pretrained"]):
        raise ValueError("Unexpected checkpoint or training dataset")
    samples = json.loads(lock.read_bytes())["items"].values()
    gaps = {}
    for split in ("train", "val", "test"):
        ticks = [r["tick"] for r in samples if r["split"] == split]
        gaps[split] = dict(photos=min(abs(t-a) for t in ticks for a in photos.tick),
                           clips=min(max(a-t, t-a-599, 0) for t in ticks for a in clips.tick))
        if min(gaps[split].values()) <= 40:
            raise ValueError(f"V7 {split} too close to GD1")
    files = ["manifest.csv", "final/zone_occupancy_gt.csv", "clip_review.csv", "line_crossing_gt.csv",
             "geometry.yaml", "independent_review/zone_occupancy_gt.csv"]
    return dict(min_gap_ticks=gaps, labels_sha256={f: digest(GT / f) for f in files},
                geometry_sha256=digest(Path("configs/geometry.yaml")), lock_sha256=digest(lock))


def reuse_predictions(directory):
    """Copy untracked detections only. Replay and score them with the current code."""
    if directory.resolve() == OUT.resolve():
        raise ValueError("Use a separate output directory")
    for model in BASELINES:
        src, dst = OUT / model, directory / model
        dst.mkdir(parents=True, exist_ok=True)
        for filename in ["model.json", *(f"{c}.npz" for c in CAMERAS)]:
            target = dst / filename
            if target.exists():
                if digest(target) != digest(src / filename):
                    raise ValueError(f"Refusing to overwrite {target}")
            else:
                shutil.copyfile(src / filename, target)


def check_inputs(directory):
    """Require equal model settings, source frames and tracker context across all runs."""
    meta, checks = None, {}
    for m in V7_MODELS:
        info = json.loads((directory / m / "model.json").read_bytes())
        common = {k: info[k] for k in ("gpu", "torch", "ultralytics", "options", "end2end")}
        if info["name"] != m or info["sha256"] != digest(weights(m)) or info["options"] != OPTIONS:
            raise ValueError(f"Wrong weights or inference options for {m}")
        if meta is not None and common != meta:
            raise ValueError("Models were run with different inference settings")
        meta = common
        for cam in CAMERAS:
            with np.load(directory / m / f"{cam}.npz") as data:
                check = dict(sha256=data["sha"].item(), frames=len(data["indices"]))
                if checks.setdefault(cam, check) != check:
                    raise ValueError(f"Different source frames for {cam}")
    if sum(x["frames"] for x in checks.values()) != 21300:
        raise ValueError("Unexpected GD1 frame count")
    return checks


def verify_baselines(directory):
    for model in BASELINES:
        for filename in ("photos.csv", "matches.csv"):
            pd.testing.assert_frame_equal(pd.read_csv(directory / model / filename),
                                          pd.read_csv(OUT / model / filename))


def score_baselines(directory):
    check_dataset()
    reuse_predictions(directory)
    score(directory, BASELINES, legacy_counter=True)
    verify_baselines(directory)


def clip_metrics(matches, clips, model):
    """Include every clip, even a zero-event clip with no predictions."""
    rows = []
    if not set(matches.file) <= set(clips.file) or not set(matches.result) <= {"TP", "FP", "FN"}:
        raise ValueError("Invalid clip or match result")
    for c in clips.itertuples():
        events = matches[matches.file == c.file]
        for kind in ("ALL", "boundary", "flow"):
            selected = events if kind == "ALL" else events[events.line_type == kind]
            tp, fp, fn = (int((selected.result == r).sum()) for r in ("TP", "FP", "FN"))
            total = 2*tp + fp + fn
            rows.append(dict(model=model, camera=c.camera_id, subset=c.split, tick=c.tick,
                             file=c.file, line_type=kind, reference=tp+fn, predicted=tp+fp,
                             tp=tp, fp=fp, fn=fn, f1=2*tp/total if total else None))
    return pd.DataFrame(rows)


def write_report(directory, reused):
    from evaluation.report_gd1_v7 import render
    from ultralytics.utils.checks import check_yaml

    audit = check_dataset()
    checks = check_inputs(directory)
    if reused:
        verify_baselines(directory)
    _, clips, events = read_labels(GT, 10000, final_photos=True)
    per_clip = []
    reference = events.groupby("file").size()
    for model in V7_MODELS:
        matches = pd.read_csv(directory / model / "matches.csv")
        table = clip_metrics(matches, clips, model)
        combined = table[table.line_type == "ALL"]
        if not combined.reference.eq(combined.file.map(reference).fillna(0)).all():
            raise ValueError("Missing clip annotations")
        per_clip.append(table)
    pd.concat(per_clip).to_csv(directory / "clips.csv", index=False)
    (directory / "checks.json").write_text(json.dumps(checks, indent=2), encoding="utf8")
    report = summary(directory, models=V7_MODELS)
    report["audit"] = dict(**audit, cached_models=list(BASELINES) if reused else [], occlusion_ratio=0.0,
                           bytetrack_sha256=digest(Path(check_yaml("bytetrack.yaml"))),
                           fps=10, tolerance_frames=5, warmup_frames=36, after_clip=10)
    (directory / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf8")
    tables(report).to_csv(directory / "comparison.csv", index=False)
    render(directory)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=DEFAULT)
    p.add_argument("--reuse-baselines", action="store_true")
    args = p.parse_args()
    check_dataset()
    args.out.mkdir(parents=True, exist_ok=False)
    if args.reuse_baselines:
        score_baselines(args.out)
        run(args.out, (CANDIDATE,))
    else:
        run(args.out, V7_MODELS)
    check_inputs(args.out)
    # Keep the published GD1 reference reproducible. benchmark_occlusion compares both counters.
    score(args.out, (CANDIDATE,) if args.reuse_baselines else V7_MODELS, legacy_counter=True)
    measure(args.out, V7_MODELS)
    write_report(args.out, args.reuse_baselines)


if __name__ == "__main__":
    main()
