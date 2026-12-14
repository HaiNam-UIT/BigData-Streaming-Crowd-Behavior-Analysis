"""Check the GD1 baseline and export comparison tables for the selected candidate."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from evaluation.report_plaza_models import occupancy, crossing
from evaluation.tune_yolo26 import CAMERAS, OUT, GRID, TUNING, select


def verify_cache(dest):
    for name in CAMERAS:
        with np.load(dest/"iou50"/f"{name}.npz") as a, np.load(OUT/"yolo26n"/f"{name}.npz") as b:
            keep = a["boxes"][:, 4] > float(np.float16(.3))
            counts = np.diff(np.r_[0, keep.cumsum()][np.r_[0, a["sizes"].cumsum()]])
            for x, y in [(a["indices"], b["indices"]), (counts, b["sizes"]), (a["boxes"][keep], b["boxes"])]:
                np.testing.assert_array_equal(x, y)


def report(dest):
    verify_cache(dest)
    locked = json.loads((dest/"selection.json").read_text(encoding="utf8"))
    grid = pd.read_csv(dest/"grid.csv")
    if set(grid.name) != {s.name for s in GRID} or select(grid.to_dict("records"))["name"] != locked["name"]:
        raise ValueError("Selection does not match calibration table")
    rows = []
    times = pd.read_csv(dest/"paired_speed.csv")
    summary = dict(selection=locked, timing={})
    for name in dict.fromkeys([GRID[0].name, locked["name"]]):
        def merged(file):
            return pd.concat([pd.read_csv(dest/name/part/(file+".csv"))
                              for part in ("calibration", "test")], ignore_index=True)
        photos, cr = merged("photos"), merged("crossing")
        if len(photos) != 210 or photos.duplicated(["camera_id", "frame_id"]).any():
            raise ValueError("Invalid photo set")
        if name == GRID[0].name:
            for file, table, keys in [("photos", photos, ["camera_id", "tick"]),
                                      ("crossing", cr, ["camera_id", "split", "line_type"])]:
                old = pd.read_csv(OUT/"yolo26n"/(file+".csv"))
                pd.testing.assert_frame_equal(table.sort_values(keys).reset_index(drop=True),
                                              old.sort_values(keys).reset_index(drop=True))
        for cam in ["ALL", *CAMERAS]:
            group = photos if cam == "ALL" else photos[photos.camera_id == cam]
            for split in ("calibration", "test", "all", "dense"):
                sample = (group if split == "all" else group[group.ground_truth_occupancy >= 10]
                          if split == "dense" else group[group.split == split])
                if sample.empty:
                    continue
                row = dict(name=name, camera=cam, split=split, **occupancy(sample),
                           raw_mae=occupancy(sample, "raw")["mae"],
                           independent_mae=occupancy(sample, gt="review")["mae"])
                if split != "dense":
                    metrics = cr[(cr.camera_id == cam) & ((cr.split == split) | (split == "all"))]
                    for kind in ["ALL", "boundary", "flow"]:
                        scores = crossing(metrics[metrics.line_type == kind])
                        if kind == "ALL":
                            row.update(scores)
                        else:
                            row[kind+"_f1"] = scores["f1"]
                rows.append(row)
        measured = times[times.name == name]
        if (len(measured) != 120 or set(zip(measured.repeat, measured.tick)) !=
                {(r, t) for r in range(1, 5) for t in range(4680, 4710)}):
            raise ValueError("Missing or duplicated timing measurements")
        summary["timing"][name] = {}
        for key in ("det_ms", "total_ms"):
            ms = measured[key]
            summary["timing"][name][key] = dict(
                fps=round(7000/float(ms.mean()), 2), p50=round(float(ms.median()), 2),
                p95=round(float(ms.quantile(.95)), 2),
                fps_by_round=[round(7000/float(g[key].mean()), 2) for _, g in measured.groupby("repeat")])
    table = pd.DataFrame(rows)
    table.to_csv(dest/"comparison.csv", index=False)
    print(table[table.camera == "ALL"].to_string(index=False))
    print(summary)
    (dest/"summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False)+"\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=TUNING)
    report(parser.parse_args().out)
