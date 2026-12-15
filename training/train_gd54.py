"""Prepare causal 10 s inputs and fit one shared Isolation Forest on Plaza V7."""
import argparse
from collections import deque
from hashlib import sha256
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import IsolationForest

from evaluation.replay_alerts import ROOT, RUNS, UPDATED, SERIES
from spatial.plaza import CAMERAS
from streaming.rules import cluster_ticks

OUT = RUNS / "gd54"
KEY = ["start_tick", "camera_id"]
FEATURES = ["occupancy", "density", "delta", "relative_delta", "flow", "flow_delta",
            "net", "opposition", "concentration", "persistence"]
SEED = 363
QUANTILE = .95


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def make_features(current, history, area):
    """Use only this finalized row and the preceding minute of the same zone."""
    prev = np.mean([r.occupancy for r in history])
    f = sum(r.forward for r in history)
    r = sum(w.reverse for w in history)
    volume = current.forward + current.reverse
    net = current.forward - current.reverse
    delta = current.occupancy - prev
    return [current.occupancy, current.occupancy / area, delta, delta / (1 + prev),
            volume, volume - (f+r)/len(history), net, -net * (f-r) / max(1, f+r),
            current.concentration, min(current.concentration, history[-1].concentration)]


def prepare(windows, areas, ranges):
    rows = []
    if windows.duplicated(KEY).any():
        raise ValueError("Duplicate camera and window")
    for camera, group in windows.groupby("camera_id"):
        history = deque(maxlen=6)
        if group.zone_id.nunique() != 1:
            raise ValueError("Zone changed during session")
        for cur in group.sort_values("start_tick").itertuples():
            t = cur.start_tick
            split, (lo, hi) = next((s, b) for s, b in ranges.items() if b[0] <= t < b[1])
            item = dict(camera_id=camera, zone_id=cur.zone_id, start_tick=t, split=split,
                        ready_tick=t+120, status="partial", isolated=False)
            if history and t != history[-1].start_tick + 100:
                history.clear()
            if min(cur.valid_ticks, cur.line_ticks) < 99:
                history.clear()
            else:
                vals = [cur.occupancy, cur.forward, cur.reverse, cur.concentration]
                if not np.isfinite(vals).all() or min(vals) < 0:
                    raise ValueError("Invalid observation")
                item["status"] = "warmup"
                if len(history) == 6:
                    item.update(zip(FEATURES, make_features(cur, history, areas[cur.zone_id])))
                    # Avoid history from another split and confirmations past its boundary.
                    item.update(status="scored", isolated=t-600 >= lo and t+120 <= hi)
                history.append(cur)
            rows.append(item)
    return pd.DataFrame(rows).sort_values(KEY).reset_index(drop=True)


def observations():
    reference = json.loads((ROOT / "docs/gd5-3-fixed.json").read_bytes())
    if json.loads((UPDATED / "report.json").read_bytes()) != reference:
        raise ValueError("Expected frozen GD5.3 replay")
    points = SERIES / "points.parquet"
    if digest(points) != reference["points_sha256"]:
        raise ValueError("Unexpected V7 positions")
    table = pd.read_csv(UPDATED / "windows.csv", usecols=KEY + [
        "zone_id", "valid_ticks", "line_ticks", "occupancy", "forward", "reverse"])
    expected = {(t, c) for t in range(0, reference["ticks"], 100) for c in CAMERAS}
    if set(map(tuple, table[KEY].values)) != expected or len(table) != len(expected):
        raise ValueError("Incomplete replay")
    # Count ticks with at least three nearby points, without applying the alert duration.
    cfg = dict(reference["config"]["gathering"], min_ticks=1)
    data = pd.read_parquet(points)
    strength = {}
    for (zone, start), g in data.groupby(["zone_id", data.tick // 100 * 100]):
        counts = cluster_ticks(g.tick.to_numpy(), g[["x_m", "y_m"]].to_numpy(), cfg)
        strength[zone, start] = max(counts.values(), default=0) / 100
    table["concentration"] = [strength.get((r.zone_id, r.start_tick), 0.) for r in table.itertuples()]
    return table


def fit(samples):
    train = samples.loc[samples.isolated & samples.split.eq("train"), FEATURES]
    val = samples.loc[samples.isolated & samples.split.eq("val"), FEATURES]
    if train.empty or val.empty:
        raise ValueError("Need train and calibration windows")
    model = IsolationForest(n_estimators=200, max_samples=min(256, len(train)), random_state=SEED, n_jobs=1)
    model.fit(train.to_numpy())
    threshold = float(np.quantile(-model.score_samples(val.to_numpy()), QUANTILE))
    return model, threshold


def train(out):
    areas = json.loads((ROOT / "docs/gd4-4.json").read_bytes())["exclusive_area_m2"]
    ranges = json.loads((ROOT / "docs/gd5-1.json").read_bytes())["ranges"]
    samples = prepare(observations(), areas, ranges)
    model, threshold = fit(samples)
    out.mkdir(exist_ok=True, parents=True)
    inputs = out / "inputs"
    inputs.mkdir(exist_ok=False)
    for chunk, group in samples.groupby(samples.start_tick // 1000):
        group.to_parquet(inputs / f"{chunk:03d}.parquet", index=False)
    joblib.dump(model, out / "forest.joblib")
    meta = dict(seed=SEED, features=FEATURES, threshold=threshold, quantile=QUANTILE,
                trees=model.n_estimators, max_samples=model.max_samples_, sklearn=sklearn.__version__,
                windows_sha256=digest(UPDATED / "windows.csv"), model_sha256=digest(out / "forest.joblib"),
                ranges=ranges, isolated=samples.loc[samples.isolated].split.value_counts().to_dict(),
                status=samples.status.value_counts().to_dict())
    (out / "model.json").write_text(json.dumps(meta, indent=2, allow_nan=False), encoding="utf-8")
    print(meta)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    train(parser.parse_args().out)
