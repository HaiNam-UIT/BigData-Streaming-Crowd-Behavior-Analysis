"""Recheck exported GD5.1 arrays against tick counts and individual crossing confirmations."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ai_service.config import load_yaml
from spatial.plaza import ROOT
from training.confirm_crossings import OUTPUT, SERIES


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check(series, out):
    report = json.loads((out / "report.json").read_bytes())
    for name, digest in report["files"].items():
        base = out if name == "confirmations.csv" else series
        require(sha256((base / name).read_bytes()).hexdigest() == digest, name)
    ticks = pd.read_parquet(series / "ticks.parquet")
    events = pd.read_csv(out / "confirmations.csv")
    cameras = load_yaml(ROOT / "producer/video_sources.yaml")["cameras"]
    areas = json.loads((ROOT / "docs/gd4-4.json").read_bytes())["exclusive_area_m2"]
    # Derive uninterrupted ranges directly from the seven-camera clock.
    total = (len(ticks) + 99)//100
    valid = ticks.complete.to_numpy(dtype=bool)
    complete = np.pad(valid, (0, 100*total - len(valid))).reshape(-1, 100).all(axis=1)
    limits = [0, int(.6*total), int(.8*total), total]
    results = {}
    for split, start, end in zip(("train", "val", "test"), limits, limits[1:]):
        spans = np.flatnonzero(np.diff(np.r_[False, complete[start:end], False])).reshape(-1, 2) + start
        require(report["ranges"][split] == [start*100, end*100], split)
        for past in (1, 3, 5):
            for ahead in (1, 3, 5):
                count = sum(max(0, b-a-6*(past+ahead)+1) for a, b in spans)
                require(report["history_check"][f"{past}m_to_{ahead}m"][split] == count, split)
        for kind in ("zones", "lines"):
            for minutes in (1, 3, 5):
                name = f"{kind}_{minutes}m_{split}"
                index = pd.read_csv(out / (name + ".csv"))
                require(index.split.eq(split).all(), name)
                require(not index.duplicated(["camera_id", "target_start_tick"]).any(), name)
                with np.load(out / (name + ".npz"), allow_pickle=False) as saved:
                    data = dict(saved)
                for key in ("camera_id", "target_start_tick"):
                    np.testing.assert_array_equal(data[key], index[key])
                stats = report[kind]
                require(data["features"].tolist() == stats["features"], name)
                np.testing.assert_allclose(data["X_scaled"], (data["X"]-stats["train_mean"])/stats["train_scale"])
                np.testing.assert_allclose(data["y"], index[data["target"].item()])
                expected = {}
                raw = []
                horizon = 6 * minutes
                for camera in cameras:
                    cam, zone = camera["camera_id"], camera["zone_id"]
                    if kind == "zones":
                        require(index.loc[index.camera_id == cam, "zone_id"].eq(zone).all(), cam)
                    for a, b in spans:
                        if kind == "zones":
                            rows = ticks[zone].iloc[100*a:100*b].to_numpy(float).reshape(-1, 100)
                            target = rows.mean(axis=1)
                            observed = np.stack([target, rows.max(axis=1), target / areas[zone]], axis=1)
                        else:
                            local = events[(events.camera_id == cam) & events.tick.between(a*100, b*100-1)]
                            confirmed = local[local.confirmed_tick < b*100]
                            directions = ("IN", "OUT", "FORWARD", "REVERSE")
                            observed = np.stack([np.bincount(
                                confirmed.loc[confirmed.direction == k, "confirmed_tick"]//100-a, minlength=b-a)
                                for k in directions], axis=1)
                            yellow = local[local.direction.isin(directions[2:])]
                            target = np.bincount(yellow.tick//100-a, minlength=b-a).astype(float)
                            target[yellow.loc[yellow.confirmed_tick >= b*100, "tick"]//100-a] = np.nan
                        raw.append(observed)
                        for i in range(6, b-a-horizon+1):
                            y = target[i:i+horizon]
                            if np.isfinite(y).all():
                                expected[cam, (a+i)*100] = observed[i-6:i], y
                if split == "train" and minutes == 1:
                    values = np.concatenate(raw)
                    require(len(values) == stats["train_rows"], name)
                    np.testing.assert_allclose(values.mean(axis=0), stats["train_mean"])
                    std = values.std(axis=0)
                    np.testing.assert_allclose(np.where(std == 0, 1, std), stats["train_scale"])
                require(len(index) == stats["sample_counts"][str(minutes)][split], name)
                keys = list(zip(index.camera_id, index.target_start_tick))
                require(set(keys) == set(expected), f"Missing or unexpected samples in {name}")
                np.testing.assert_array_equal(index.history_start_tick, index.target_start_tick - 600)
                np.testing.assert_array_equal(index.target_stop_tick, index.target_start_tick + horizon * 100)
                np.testing.assert_allclose(data["X"], np.stack([expected[k][0] for k in keys]))
                np.testing.assert_allclose(data["future"], np.stack([expected[k][1] for k in keys]))
                if kind == "zones":
                    np.testing.assert_allclose(data["y"], data["future"].mean(axis=1))
                    np.testing.assert_allclose(index.end_occupancy, data["future"][:, -1])
                else:
                    np.testing.assert_allclose(data["y"], data["future"].sum(axis=1))
                results[name] = len(index)
    print(f"Verified {len(results)} CSV/NPZ pairs, {sum(results.values())} rows against ticks and events")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series", type=Path, default=SERIES)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    check(**vars(parser.parse_args()))
