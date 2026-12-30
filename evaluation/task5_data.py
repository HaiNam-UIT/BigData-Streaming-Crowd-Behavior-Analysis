"""Input contracts and integrity checks for the two separate Plaza protocols."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from training.series import FEATURES, TARGETS, build_splits
from training.temporal import FEATURES as GD_FEATURES, GROUPS, STEP
from training.confirm_crossings import OUTPUT as GD, SERIES, RUNS
from evaluation.check_gd51 import check

LEGACY = RUNS / "train_v1"
CAMERAS = [f"CAM{i:02d}" for i in range(1, 8)]
KEY = ["split", "camera_id", "history_start_tick", "target_start_tick", "target_stop_tick"]


def read(path):
    return json.loads(path.read_bytes())


def save(path, data):
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, allow_nan=False, indent=2)


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def snapshot(root):
    old = RUNS / "gd62_task4_20261223_1433"
    files = set(read(old/"before.json")) if (old/"before.json").is_file() else set()
    for folder in [old, LEGACY, SERIES, Path("artifacts/models"), Path("configs"), *RUNS.glob("gd5*")]:
        if folder.is_dir():
            files.update(p.as_posix() for p in folder.rglob("*") if p.is_file())
    files.update(p.as_posix() for p in Path("docs").glob("gd5*") if p.is_file())
    files.update(["training/series.py", "training/temporal.py", "evaluation/forecast_baselines.py",
                  "evaluation/check_gd51.py"])
    save(root/"before.json", {p:digest(p) for p in sorted(files)})


@dataclass
class Batch:
    split: str
    keys: pd.DataFrame
    x: np.ndarray
    y: np.ndarray

    def validate(self, minutes):
        n = len(self.keys)
        if (not n or self.x.shape != (n, 6, 5) or self.y.shape != (n, 2)
                or self.keys.duplicated(["camera_id", "target_start_tick"]).any()
                or set(self.keys.split) != {self.split} or set(self.keys.camera_id) != set(CAMERAS)
                or not (self.keys.target_start_tick - self.keys.history_start_tick).eq(600).all()
                or not (self.keys.target_stop_tick - self.keys.target_start_tick).eq(600*minutes).all()
                or not all(np.isfinite(a).all() and (a >= 0).all() for a in (self.x, self.y))):
            raise ValueError(f"Invalid or incomplete {self.split} data")


def validate(parts, minutes):
    for split in GROUPS:
        parts[split].validate(minutes)
    for a, b in zip(GROUPS, GROUPS[1:]):
        if parts[a].keys.target_stop_tick.max() > parts[b].keys.history_start_tick.min():
            raise ValueError("History or target crosses the chronological split")


def legacy_data():
    df = pd.read_csv(LEGACY/"plaza_10s.csv")
    splits = build_splits(df)
    parts = {}
    for split, (x, y, pairs, _, _) in splits.items():
        keys = pd.DataFrame(pairs, columns=["camera_id", "target_start_tick"])
        keys["split"] = split
        keys["history_start_tick"] = keys.target_start_tick - 600
        keys["target_stop_tick"] = keys.target_start_tick + 600
        parts[split] = Batch(split, keys[KEY].copy(), x.astype(float), y.astype(float))
    validate(parts, 1)
    stop = int(.6 * df.start_tick.nunique()) * STEP
    train = df[df.start_tick < stop].sort_values(["camera_id", "start_tick"])
    return parts, train


def v7_data(minutes):
    parts, excluded = {}, {}
    for split in GROUPS:
        records = []
        for task, target in zip(("zones", "lines"), TARGETS):
            path = GD / f"{task}_{minutes}m_{split}"
            meta = pd.read_csv(path.with_suffix(".csv"))
            with np.load(path.with_suffix(".npz"), allow_pickle=False) as data:
                if (data["features"].tolist() != GD_FEATURES[task] or data["target"].item() != target
                        or meta.duplicated(KEY).any()):
                    raise ValueError(f"Unexpected schema for {path}")
                for field in ("camera_id", "target_start_tick"):
                    np.testing.assert_array_equal(meta[field], data[field])
                np.testing.assert_allclose(meta[target], data["y"])
                records.append((meta[KEY], data["X"], data["y"]))
        (zones, zx, zy), (lines, lx, ly) = records
        # Only use origins with both targets. Some train labels were confirmed too late.
        pos = pd.MultiIndex.from_frame(zones).get_indexer(pd.MultiIndex.from_frame(lines))
        if (pos < 0).any() or (split != "train" and len(zones) != len(lines)):
            raise ValueError("Missing paired targets")
        excluded[split] = len(zones) - len(lines)
        x = np.concatenate([zx[pos, :, :1], lx], axis=2)
        parts[split] = Batch(split, lines.copy(), x, np.column_stack([zy[pos], ly]))
    validate(parts, minutes)
    z, l = (pd.read_csv(GD / f"{k}_10s.csv") for k in ("zones", "lines"))
    by = ["camera_id", "start_tick", "split", "complete"]
    raw = z[by+["occupancy"]].merge(l[by+FEATURES[1:]], on=by, validate="one_to_one")
    if len(raw) != len(z) or len(raw) != len(l):
        raise ValueError("Unmatched time series")
    raw.loc[~raw.complete, FEATURES] = np.nan
    train = raw[raw.split == "train"].sort_values(["camera_id", "start_tick"])
    return parts, train, excluded


def prepare():
    check(SERIES, GD)
    legacy, old = legacy_data()
    yield "legacy", 1, legacy, old, {}
    for minutes in (1, 3, 5):
        yield "v7", minutes, *v7_data(minutes)
