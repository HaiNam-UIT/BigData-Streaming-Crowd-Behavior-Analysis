"""GD5.2. Compare fixed one-minute histories on the V7 validation and test splits."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ai_service.config import load_yaml
from evaluation.check_gd51 import check, require
from spatial.plaza import CAMERAS, ROOT
from training.confirm_crossings import OUTPUT, SERIES
from training.temporal import FEATURES, MINUTE

HORIZONS = (1, 3, 5)
METHODS = ("last_10s", "mean_60s", "ewma_60s")
ALPHA = 2 / (MINUTE + 1)
TARGETS = {"zones": "mean_occupancy", "lines": "flow_crossings"}
RESULTS = ROOT / "artifacts/runs/gd52"


def forecast(x, kind, minutes):
    """Predict from six completed bins, oldest first. No labels or future inputs."""
    if kind not in TARGETS or minutes not in HORIZONS:
        raise ValueError("Unknown task or horizon")
    x = np.asarray(x, dtype=float)
    if (x.ndim != 3 or x.shape[1:] != (MINUTE, len(FEATURES[kind]))
            or not np.isfinite(x).all() or np.any(x < 0)):
        raise ValueError("Expected six complete nonnegative bins in GD5.1 feature order")
    fields = FEATURES[kind]
    if kind == "zones":
        series = x[:, :, fields.index("occupancy")]
        multiplier = 1
    else:
        series = x[:, :, fields.index("FORWARD")] + x[:, :, fields.index("REVERSE")]
        multiplier = minutes * MINUTE
    # Normalize over the six available bins. No state carries across sample boundaries.
    weights = (1 - ALPHA) ** np.arange(MINUTE - 1, -1, -1)
    return {"last_10s": series[:, -1] * multiplier,
            "mean_60s": series.mean(axis=1) * multiplier,
            "ewma_60s": np.average(series, axis=1, weights=weights) * multiplier}


def samples(source, kind, minutes, split, ids):
    base = source / f"{kind}_{minutes}m_{split}"
    index = pd.read_csv(base.with_suffix(".csv"))
    require(index.split.eq(split).all(), f"Incorrect split in {base}")
    location = "zone_id" if kind == "zones" else "line_id"
    require(index[location].equals(index.camera_id.map(ids)), f"Incorrect location in {base}")
    with np.load(base.with_suffix(".npz"), allow_pickle=False) as data:
        require(data["features"].tolist() == FEATURES[kind], f"Wrong feature order in {base}")
        require(data["target"].item() == TARGETS[kind], f"Wrong target in {base}")
        np.testing.assert_array_equal(index.camera_id, data["camera_id"])
        np.testing.assert_array_equal(index.target_start_tick, data["target_start_tick"])
        predictions = forecast(data["X"], kind, minutes)
        y = data["y"]
        np.testing.assert_allclose(index[TARGETS[kind]], y)
    require(np.isfinite(y).all() and (y >= 0).all(), f"Invalid labels in {base}")
    return index[["split", "camera_id", "history_start_tick", "target_start_tick",
                  "target_stop_tick"]].assign(kind=kind, minutes=minutes, location=index[location],
                                             actual=y, **predictions)


def scores(rows):
    result = {}
    for method in METHODS:
        error = rows[method].to_numpy() - rows.actual.to_numpy()
        require(len(error) > 0 and np.isfinite(error).all(), "Invalid or empty evaluation")
        result[method] = {"MAE": float(np.abs(error).mean()),
                          "RMSE": float(np.sqrt(np.mean(error**2)))}
    return result


def choose(validation):
    require(set(validation.split) == {"val"}, "Select on validation only")
    metrics = scores(validation)
    return min(METHODS, key=lambda m: (metrics[m]["MAE"], metrics[m]["RMSE"]))


def benchmark(source):
    geometry = load_yaml(ROOT / "configs/geometry.yaml")
    ids = {"zones": {z["camera_id"]: z["zone_id"] for z in geometry["zones"]},
           "lines": {l["camera_id"]: l["line_id"] for l in geometry["lines"] if l["line_type"] == "flow"}}
    results, predictions, details = [], [], []
    for minutes in HORIZONS:
        for kind in TARGETS:
            val = samples(source, kind, minutes, "val", ids[kind])
            method = choose(val)
            test = samples(source, kind, minutes, "test", ids[kind])
            require(val.target_stop_tick.max() <= test.history_start_tick.min(), "Overlapping splits")
            for rows in (val, test):
                split = rows.split.iloc[0]
                origins = rows.target_start_tick.nunique()
                require(set(rows.camera_id) == set(CAMERAS) and len(rows) == origins * len(CAMERAS)
                        and not rows.duplicated(["camera_id", "target_start_tick"]).any(),
                        "Expected the same forecast times for all seven cameras")
                predictions.append(rows.assign(selected=method, prediction=rows[method]))
                results.append(dict(kind=kind, minutes=minutes, split=split, rows=len(rows),
                                    origins=origins, selected=method, scores=scores(rows)))
                for cam, group in rows.groupby("camera_id"):
                    for name, errors in scores(group).items():
                        details.append(dict(kind=kind, minutes=minutes, split=split, camera_id=cam,
                                            location=ids[kind][cam], rows=len(group), method=name,
                                            selected=name == method, **errors))
    return results, pd.concat(predictions, ignore_index=True), pd.DataFrame(details)


def run(series, source, out):
    check(series, source)
    results, predictions, details = benchmark(source)
    out.mkdir(parents=True, exist_ok=True)
    predictions.to_csv(out / "forecasts.csv", index=False)
    details.to_csv(out / "by_camera.csv", index=False)
    report = dict(history_seconds=60, bin_seconds=10, ewma_alpha=ALPHA, targets=TARGETS,
                  selection="Minimum pooled validation MAE, then RMSE, then method order",
                  methods=METHODS, results=results)
    (out / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    for row in results:
        print(row["kind"], row["minutes"], row["split"], row["selected"],
              [(name, round(e["MAE"], 4), round(e["RMSE"], 4)) for name, e in row["scores"].items()])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series", type=Path, default=SERIES)
    parser.add_argument("--source", type=Path, default=OUTPUT)
    parser.add_argument("--out", type=Path, default=RESULTS)
    run(**vars(parser.parse_args()))
