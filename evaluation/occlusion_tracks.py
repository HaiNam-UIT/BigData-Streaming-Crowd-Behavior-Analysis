"""Cache identical ByteTrack observations for paired GD1 line-counter trials."""
from pathlib import Path
from types import SimpleNamespace
import json

import numpy as np
import yaml

from evaluation.benchmark_gd1_v7 import DEFAULT, check_dataset, check_inputs, digest
from evaluation.benchmark_plaza_models import CAMERAS, GT, V7_MODELS, ranges
from evaluation.evaluate_plaza import read_labels

ROOT = Path("artifacts/runs/plaza_occlusion")


def prepare():
    from ultralytics.engine.results import Boxes
    from ultralytics.trackers.byte_tracker import BYTETracker
    from ultralytics.utils.checks import check_yaml

    audit = check_dataset()
    original = json.loads((DEFAULT / "summary.json").read_bytes())["audit"]
    config = Path(check_yaml("bytetrack.yaml"))
    if digest(config) != original["bytetrack_sha256"] or audit["labels_sha256"] != original["labels_sha256"]:
        raise ValueError("Tracker or GD1 labels changed")
    check_inputs(DEFAULT)
    cfg = SimpleNamespace(**yaml.safe_load(config.read_bytes()))
    photos, clips, _ = read_labels(GT, 10000, final_photos=True)
    for model in V7_MODELS:
        folder = ROOT / model
        folder.mkdir(parents=True, exist_ok=True)
        for cam in CAMERAS:
            spans = ranges(photos[photos.camera_id == cam], clips[clips.camera_id == cam])
            with np.load(DEFAULT / model / f"{cam}.npz") as raw:
                indices, sizes, boxes = raw["indices"], raw["sizes"], raw["boxes"]
            if not np.array_equal(indices, np.concatenate([np.arange(*s) for s in spans])) or sum(sizes) != len(boxes):
                raise ValueError("Unexpected detector coverage")
            starts = {start for start, _ in spans}
            rows = []
            for frame, size, offset in zip(indices.tolist(), sizes.tolist(), (sizes.cumsum()-sizes).tolist(), strict=True):
                if frame in starts:
                    tracker = BYTETracker(cfg)
                    start = frame
                for x, y, xx, yy, tid, *_ in tracker.update(Boxes(boxes[offset:offset+size], (540, 960))).tolist():
                    rows.append((start, frame, tid, (max(0., x)+min(960., xx))/2, min(540., yy), max(0., y)))
            np.save(folder / f"{cam}.npy", np.array(rows, dtype=float))
            print(model, cam, len(rows), flush=True)


if __name__ == "__main__":
    prepare()
