"""Rebuild ByteTrack on contiguous spans and score counts and finite line crossings."""
import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import yaml

from ai_service.virtual_line import (CrossingTracker, LineCountingConfig,
                                     load_lines_from_dict, load_zones_from_dict)
from evaluation.benchmark_plaza_models import CAMERAS, GT, MODELS, OPTIONS, OUT, V7_MODELS, ranges, weights
from evaluation.evaluate_plaza import compare_clip, load_geometry, original_line_settings, read_labels, summarize


def replay(path, name, photos, clips, geo, tracker_config, *, confidence=None, subset=False):
    from ultralytics.engine.results import Boxes
    from ultralytics.trackers.byte_tracker import BYTETracker

    zone, = [z for z in load_zones_from_dict(geo) if z.camera_id == name]
    lines = [line for line in load_lines_from_dict(geo) if line.camera_id == name]
    if set(photos.zone_id) | set(clips.zone_id) != {zone.zone_id} or len(lines) != 2:
        raise ValueError(f"Wrong geometry for {name}")
    cfg = LineCountingConfig(fps=10, **geo["line_counting"])
    spans = ranges(photos, clips)
    expected = np.concatenate([np.arange(a, b) for a, b in spans])
    with np.load(path) as data:
        indices, sizes, boxes = data["indices"], data["sizes"], data["boxes"]
        digest = data["sha"].item()
    if subset:
        # Select complete spans by frame index, retaining the offsets into the full box array.
        selected = np.isin(indices, expected)
    else:
        selected = np.ones(len(indices), dtype=bool)
    if (not np.array_equal(indices[selected], expected) or sizes.shape != indices.shape or sizes.sum() != len(boxes)
            or np.any(sizes < 0) or not np.isfinite(boxes).all()):
        raise ValueError(f"Wrong frame coverage for {name}")
    events, predictions = [], {}
    targets = set(photos.frame_id)
    offsets = np.cumsum(sizes) - sizes
    starts = {a for a, _ in spans}
    for frame, size, offset in zip(expected.tolist(), sizes[selected].tolist(), offsets[selected].tolist(), strict=True):
        if frame in starts:
            tracker = BYTETracker(tracker_config)
            states = {}
        det = boxes[offset:offset+size]
        if confidence is not None:
            det = det[det[:, 4] > float(np.float16(confidence))]
        tracked = tracker.update(Boxes(det, (540, 960)))
        n = 0
        for x, y, xx, yy, tid, *_ in tracked.tolist():
            foot = (max(0., x) + min(960., xx)) / 2., min(540., yy)
            n += zone.contains(*foot)
            if tid not in states:
                states[tid] = [CrossingTracker(line, cfg) for line in lines]
            for state in states[tid]:
                event = state.update(frame, *foot, str(frame/10), geo["site_id"], geo["session_id"], int(tid),
                                     top=max(0., y))
                if event is not None:
                    events.append(event)
        if frame in targets:
            raw = sum(zone.contains((x+xx)/2, yy) for x, _, xx, yy, *_ in det.tolist())
            predictions[frame] = (raw, int(n))
    return predictions, events, digest, len(expected)


def score(directory, models, *, legacy_counter=False):
    from ultralytics.utils.checks import check_yaml
    tracker_path = Path(check_yaml("bytetrack.yaml"))
    tracker_cfg = SimpleNamespace(**yaml.safe_load(tracker_path.read_text(encoding="utf8")))
    geo = load_geometry(GT/"geometry.yaml", Path("configs/geometry.yaml"))
    if legacy_counter:
        geo = original_line_settings(geo)
        geo["line_counting"]["occlusion_ratio"] = 0.0
    source, clips, labels = read_labels(GT, 10000, final_photos=True)
    review = pd.read_csv(GT/"independent_review/zone_occupancy_gt.csv")
    source["review"] = source.file.map(review.set_index("file").ground_truth_occupancy)
    if source.review.isna().any():
        raise ValueError("Missing independent photo labels")
    checks = {}
    for model in models:
        sub = directory/model
        info = json.loads((sub/"model.json").read_text(encoding="utf8"))
        if (info["name"] != model or info["options"] != OPTIONS
                or info["sha256"] != hashlib.sha256(weights(model).read_bytes()).hexdigest()):
            raise ValueError(f"Invalid model metadata for {model}")
        photos = source.copy()
        rows = []
        for name in CAMERAS:
            ph = photos[photos.camera_id == name]
            cl = clips[clips.camera_id == name]
            pred, events, digest, n = replay(sub/f"{name}.npz", name, ph, cl, geo, tracker_cfg)
            check = dict(sha256=digest, frames=n)
            if checks.setdefault(name, check) != check:
                raise ValueError(f"Different image data on {name}")
            photos.loc[ph.index, ["raw", "predicted"]] = [pred[i] for i in ph.frame_id]
            for c in cl.itertuples():
                gt = list(labels[labels.file == c.file].itertuples())
                rows.extend(compare_clip(c, gt, events, 5))
            print(model, name, n, "frames scored", flush=True)
        photos = photos[["camera_id", "tick", "frame_id", "split", "ground_truth_occupancy",
                         "review", "raw", "predicted"]].astype({"raw": int, "predicted": int})
        matches = pd.DataFrame(rows)
        occ, cross = summarize(photos, clips, matches)
        if int((matches.result != "FP").sum()) != len(labels):
            raise ValueError("Incomplete annotation matching")
        for filename, table in (("photos", photos), ("matches", matches), ("occupancy", occ),
                                ("crossing", cross)):
            table.to_csv(sub/f"{filename}.csv", index=False)
        print(occ[occ.camera_id == "ALL"].to_string(index=False))
        print(cross[cross.camera_id == "ALL"].to_string(index=False), flush=True)
    if set(models) in (set(MODELS), set(V7_MODELS)):
        (directory/"checks.json").write_text(json.dumps(checks, indent=2), encoding="utf8")
    return checks


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--models", choices=(*MODELS, "yolo26n_v7"), nargs="+", default=MODELS)
    args = parser.parse_args()
    score(args.out, args.models)
