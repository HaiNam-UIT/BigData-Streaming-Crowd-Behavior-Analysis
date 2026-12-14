"""Select one YOLO26n / ByteTrack setting using the GD1 calibration split only."""
import argparse
from dataclasses import dataclass, asdict
from pathlib import Path
from types import SimpleNamespace
import json

import numpy as np
import pandas as pd
import yaml

from evaluation.benchmark_plaza_models import CAMERAS, GT, OUT, ranges
from evaluation.cache_yolo26 import IOUS, MIN_CONF, TUNING
from evaluation.evaluate_plaza import compare_clip, load_geometry, read_labels, summarize
from evaluation.report_plaza_models import crossing, occupancy
from evaluation.score_plaza_models import replay


@dataclass(frozen=True)
class Setting:
    name: str
    iou: float
    conf: float
    high: float
    new: float
    match: float
    fuse: bool

    def tracker(self):
        return dict(tracker_type="bytetrack", track_high_thresh=self.high, track_low_thresh=.1,
                    new_track_thresh=self.new, track_buffer=30, match_thresh=self.match,
                    fuse_score=self.fuse)


PROFILES = [
    ("default", .30, .25, .25, .80, True),
    ("recover", .10, .25, .25, .80, True),
    ("moderate", .15, .20, .25, .75, False),
    ("low", .10, .15, .20, .70, False),
    ("strict", .10, .20, .30, .65, False),
]
GRID = [Setting(f"{p[0]}_{round(i*100)}", i, *p[1:]) for i in IOUS for p in PROFILES]


def select(rows):
    """Require non-worse F1 and dense MAE, then minimise MAE with F1 as tie-breaker."""
    if any(r["split"] != "calibration" for r in rows):
        raise ValueError("Selection requires calibration metrics only")
    baseline, = [r for r in rows if r["name"] == GRID[0].name]
    valid = [r for r in rows if r["f1"] >= baseline["f1"]
             and r["dense_mae"] <= baseline["dense_mae"]]
    return min(valid, key=lambda r: (r["mae"], -r["f1"], r["over"], r["dense_mae"]))


def evaluate(dest, setting, part, ph, cl, labels, geo, checks):
    photos = ph[ph.split == part].copy()
    clips = cl[cl.split == part]
    tracker = SimpleNamespace(**setting.tracker())
    rows = []
    sub = dest/setting.name/part
    sub.mkdir(parents=True, exist_ok=True)
    for name in CAMERAS:
        sample = photos[photos.camera_id == name]
        videos = clips[clips.camera_id == name]
        path = dest/f"iou{round(100*setting.iou)}"/f"{name}.npz"
        pred, events, digest, _ = replay(path, name, sample, videos, geo, tracker,
                                         confidence=setting.conf, subset=True)
        if digest != checks[name]["sha256"]:
            raise ValueError("Wrong image set")
        photos.loc[sample.index, ["raw", "predicted"]] = [pred[i] for i in sample.frame_id]
        for c in videos.itertuples():
            gt = list(labels[labels.file == c.file].itertuples())
            rows.extend(compare_clip(c, gt, events, 5))
    matches = pd.DataFrame(rows)
    if int((matches.result != "FP").sum()) != labels.file.isin(clips.file).sum():
        raise ValueError("Missing annotations")
    photos = photos[["camera_id", "tick", "frame_id", "split", "ground_truth_occupancy",
                     "review", "raw", "predicted"]].astype({"raw": int, "predicted": int})
    occ, cr = summarize(photos, clips, matches)
    for filename, table in (("photos", photos), ("matches", matches), ("occupancy", occ), ("crossing", cr)):
        table.to_csv(sub/f"{filename}.csv", index=False)
    dense = photos[photos.ground_truth_occupancy >= 10]
    total = cr[(cr.camera_id == "ALL") & (cr.line_type == "ALL")]
    row = dict(**asdict(setting), split=part, **occupancy(photos),
               raw_mae=occupancy(photos, "raw")["mae"], review_mae=occupancy(photos, gt="review")["mae"],
               dense_mae=occupancy(dense)["mae"] if len(dense) else None,
               dense_pred=int(dense.predicted.sum()) if len(dense) else None, **crossing(total))
    print(part, setting.name, row["mae"], row["dense_mae"], row["f1"], flush=True)
    return row


def run(dest):
    cache = json.loads((dest/"cache.json").read_text(encoding="utf8"))
    checks = json.loads((OUT/"checks.json").read_text(encoding="utf8"))
    if (cache["ious"] != list(IOUS) or cache["min_conf"] != MIN_CONF or cache["sources"] != checks
            or cache["model"] != json.loads((OUT/"yolo26n/model.json").read_text(encoding="utf8"))):
        raise ValueError("Incompatible detection cache")
    geo = load_geometry(GT/"geometry.yaml", Path("configs/geometry.yaml"))
    ph, cl, labels = read_labels(GT, 10000, final_photos=True)
    review = pd.read_csv(GT/"independent_review/zone_occupancy_gt.csv")
    ph["review"] = ph.file.map(review.set_index("file").ground_truth_occupancy)
    if ph.review.isna().any():
        raise ValueError("Incomplete independent counts")
    for name in CAMERAS:
        p, c = ph[ph.camera_id == name], cl[cl.camera_id == name]
        a, b = [ranges(p[p.split == part], c[c.split == part]) for part in ("calibration", "test")]
        if a[-1][1] >= b[0][0]:
            raise ValueError("Overlapping tracker warm-up")
    inputs = ph, cl, labels, geo, checks
    rows = []
    for setting in GRID:
        rows.append(evaluate(dest, setting, "calibration", *inputs))
        pd.DataFrame(rows).to_csv(dest/"grid.csv", index=False)
    winner = select(rows)
    chosen, = [s for s in GRID if s.name == winner["name"]]
    frozen = dict(name=chosen.name, model="yolo26n.pt", conf_threshold=chosen.conf,
                  iou_threshold=chosen.iou, tracker=chosen.tracker())
    (dest/"selection.json").write_text(json.dumps(frozen, indent=2), encoding="utf8")
    print("Locked before test:", frozen, flush=True)
    test = [evaluate(dest, setting, "test", *inputs) for setting in dict.fromkeys([GRID[0], chosen])]
    pd.DataFrame(test).to_csv(dest/"test.csv", index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=TUNING)
    run(parser.parse_args().out)
