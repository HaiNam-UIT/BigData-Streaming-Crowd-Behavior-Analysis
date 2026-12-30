"""Paired GD1 comparison using observations from evaluation.occlusion_tracks."""
from collections import Counter
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from ai_service.virtual_line import (CrossingTracker, LineCountingConfig, load_lines_from_dict,
                                     load_zones_from_dict)
from evaluation.benchmark_gd1_v7 import check_inputs, clip_metrics
from evaluation.evaluate_plaza import DIRECTIONS, compare_clip, load_geometry, original_line_settings, read_labels
from evaluation.occlusion_tracks import CAMERAS, DEFAULT, GT, ROOT, V7_MODELS


def proposals(clips, original):
    notes = pd.read_csv("docs/plaza-review13.csv")
    review = pd.read_csv("docs/benchmark-gd1-v7-review96.csv")
    choices = review[review.review == "Nghi thiếu nhãn"]
    rows = choices.merge(notes, on="id", validate="one_to_one", suffixes=("_prediction", ""))
    if len(rows) != 13 or len(notes) != 13 or not rows.decision.isin(["hold", "propose"]).all():
        raise ValueError("Incomplete review")
    extra = []
    for r in rows[rows.decision == "propose"].itertuples():
        clip = clips.set_index("file").loc[r.file]
        offset = int(r.frame) - clip.frame_id
        if (r.frame % 1 or not 0 <= offset < 600 or r.camera != clip.camera_id
                or not any(r.line == clip[k + "_id"] and r.direction in dirs for k, dirs in DIRECTIONS.items())):
            raise ValueError("Invalid proposal")
        extra.append(dict(file=r.file, camera_id=r.camera, frame_id=int(r.frame), clip_frame=offset,
                          tick=clip.tick + offset, line_id=r.line, direction=r.direction,
                          reviewer="automated_model_proposal", notes=r.observation))
    proposed = pd.concat([original, pd.DataFrame(extra)], ignore_index=True)
    if len(proposed) != 628 or len(original) != 621:
        raise ValueError("Expected 621 GD1 labels and 7 provisional additions")
    proposed.to_csv(ROOT / "proposed_only_ground_truth.csv", index=False)
    rows.to_csv(ROOT / "review13.csv", index=False, encoding="utf-8-sig")
    return proposed


def replay(data, lines, zone, targets, config):
    events, counts = [], Counter()
    start = None
    for span, frame, tid, x, y, top in data:
        if span != start:
            start, states = span, {}
        if frame in targets:
            counts[frame] += int(zone.contains(x, y))
        if tid not in states:
            states[tid] = [CrossingTracker(line, config) for line in lines]
        for state in states[tid]:
            event = state.update(int(frame), x, y, "", "PLAZA_01", "session_001", int(tid), top=top)
            if event:
                events.append(event)
    return counts, events


def main():
    check_inputs(DEFAULT)
    geo = load_geometry(GT / "geometry.yaml", Path("configs/geometry.yaml"))
    config = LineCountingConfig(fps=10, **original_line_settings(geo)["line_counting"])
    photos, clips, original = read_labels(GT, 10000, final_photos=True)
    labels = {"original": original, "proposed": proposals(clips, original)}
    results, detail = [], []
    for model in V7_MODELS:
        observed = pd.read_csv(DEFAULT / model / "photos.csv")
        keys = ["camera_id", "frame_id", "split", "ground_truth_occupancy"]
        pd.testing.assert_frame_equal(observed[keys].sort_values(keys).reset_index(drop=True),
                                      photos[keys].sort_values(keys).reset_index(drop=True), check_dtype=False)
        for version, cfg in [("before", replace(config, occlusion_ratio=0)), ("after", config)]:
            all_events = []
            for camera in CAMERAS:
                lines = [l for l in load_lines_from_dict(geo) if l.camera_id == camera]
                zone, = [z for z in load_zones_from_dict(geo) if z.camera_id == camera]
                ph = observed[observed.camera_id == camera]
                data = np.load(ROOT / model / f"{camera}.npy").tolist()
                counts, events = replay(data, lines, zone, set(ph.frame_id), cfg)
                if any(counts[p.frame_id] != p.predicted for p in ph.itertuples()):
                    raise ValueError(f"Occupancy changed for {model} {camera}")
                all_events.extend(events)
            for label, gt in labels.items():
                rows = [row for c in clips.itertuples()
                        for row in compare_clip(c, list(gt[gt.file == c.file].itertuples()), all_events, 5)]
                matches = pd.DataFrame(rows)
                if version == "before" and label == "original":
                    pd.testing.assert_frame_equal(matches, pd.read_csv(DEFAULT / model / "matches.csv"))
                matches.to_csv(ROOT / model / f"{label}_{version}.csv", index=False)
                per_clip = clip_metrics(matches, clips, model)
                if per_clip[per_clip.line_type == "ALL"].reference.sum() != len(gt):
                    raise ValueError("Missing labels")
                detail.append(per_clip.assign(labels=label, version=version))
                for split in ("all", "calibration", "test"):
                    subset = matches if split == "all" else matches[matches.split == split]
                    images = observed if split == "all" else observed[observed.split == split]
                    for cam in ("ALL", *CAMERAS):
                        group = subset if cam == "ALL" else subset[subset.camera_id == cam]
                        ph = images if cam == "ALL" else images[images.camera_id == cam]
                        err = ph.predicted - ph.ground_truth_occupancy
                        tp, fp, fn = [int(group.result.eq(r).sum()) for r in ("TP", "FP", "FN")]
                        results.append(dict(model=model, version=version, labels=label, split=split,
                                            camera=cam, images=len(ph), mae=err.abs().mean(),
                                            rmse=np.sqrt((err**2).mean()), tp=tp, fp=fp, fn=fn,
                                            precision=tp/(tp+fp) if tp+fp else None,
                                            recall=tp/(tp+fn) if tp+fn else None,
                                            f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None))
            print(model, version, "verified", flush=True)
    metrics = pd.DataFrame(results)
    metrics.to_csv(ROOT / "metrics.csv", index=False)
    pd.concat(detail).to_csv(ROOT / "clips.csv", index=False)
    print(metrics[metrics.camera == "ALL"].round(4).to_string(index=False))


if __name__ == "__main__":
    main()
