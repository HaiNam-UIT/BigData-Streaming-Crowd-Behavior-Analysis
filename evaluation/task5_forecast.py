"""Task 5. Run the historical replay and the V7 multi-horizon benchmark side by side."""
from __future__ import annotations

import argparse
from importlib.metadata import version
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import torch

from evaluation.task5_data import LEGACY, RUNS, TARGETS, digest, prepare, read, save, snapshot
from evaluation.task5_models import (
    BASE, METHODS, arima_fit, arima_predict, choose, combine, errors, gru_predict,
    moving, train_gru, tree_candidates, tree_predict, tune_weights,
)


def fit_target(train, val, minutes, col, arimas, val_gru, directory):
    target = TARGETS[col]
    ma = moving(val.x, minutes, col)
    ma_name, ma_scores = choose(val, col, {k:v for k,v in ma.items() if k.startswith("mean_")})
    ar = {key:arima_predict(cfg, val, minutes, col) for key,cfg in arimas[target].items()}
    ar_name, ar_scores = choose(val, col, ar)
    candidates = tree_candidates(train, col)
    trees = {key:tree_predict(model, val) for key,model in candidates.items()}
    tree_name, tree_scores = choose(val, col, trees)
    # LightGBM stores byte offsets. Never translate LF to CRLF on Windows.
    model_path = directory/f"{target}.txt"
    with model_path.open("xb") as f:
        f.write(candidates[tree_name].model_to_string().encode("utf8"))
    reloaded = lgb.Booster(model_file=str(model_path))
    np.testing.assert_allclose(tree_predict(reloaded, val), trees[tree_name], rtol=1e-12, atol=1e-12)
    predictions = dict(moving_average=ma[ma_name], arima=ar[ar_name], lightgbm=trees[tree_name], gru=val_gru)
    weights = tune_weights(val, col, predictions)
    return dict(moving_average=ma_name, arima=ar_name, lightgbm=tree_name, weights=weights,
                validation=dict(ma=ma_scores, arima=ar_scores, lightgbm=tree_scores))


def predict(batch, minutes, cfg, arimas, checkpoint, directory):
    """Only past features and camera keys enter inference. Labels enter the output for scoring."""
    gru = gru_predict(checkpoint, batch)
    frames = []
    for col, target in enumerate(TARGETS):
        choice = cfg["targets"][target]
        ma = moving(batch.x, minutes, col)
        trees = lgb.Booster(model_file=str(directory/f"{target}.txt"))
        ar = arima_predict(arimas[target][choice["arima"]], batch, minutes, col)
        values = dict(last_10s=ma["last_10s"], mean_60s=ma["mean_60s"], ewma_60s=ma["ewma_60s"],
                      moving_average=ma[choice["moving_average"]], arima=ar,
                      lightgbm=tree_predict(trees, batch), gru=gru[:, col])
        values.update(combine(values, choice["weights"]))
        for k in METHODS:
            if not np.isfinite(values[k]).all() or np.any(values[k] < 0):
                raise ValueError(f"Invalid prediction for {k}")
        frames.append(batch.keys.assign(protocol=cfg["protocol"], minutes=minutes, target=target,
                                        actual=batch.y[:,col], **values))
    return pd.concat(frames, ignore_index=True)


def check_references(frame):
    old = pd.read_csv(LEGACY/"series/forecasts.csv")
    v7 = pd.read_csv(RUNS/"gd52/forecasts.csv")
    legacy = frame[(frame.protocol == "legacy") & (frame.split == "test")]
    current = frame[frame.protocol == "v7"].copy()
    for name in TARGETS:
        subset = legacy[legacy.target == name]
        joined = subset.merge(old, on=["camera_id","target_start_tick"], validate="one_to_one")
        if len(joined) != len(subset) or len(joined) != len(old):
            raise ValueError("Historical test keys changed")
        for method, column in [("actual","target"),("gru","gru"),("mean_60s","persistence")]:
            np.testing.assert_allclose(joined[method], joined[f"{name}_{column}"], atol=2e-6, rtol=1e-6)
    current["kind"] = current.target.map(dict(zip(TARGETS, ("zones", "lines"))))
    keys = ["kind","minutes","split","camera_id","history_start_tick","target_start_tick","target_stop_tick"]
    joined = current.merge(v7, on=keys, validate="one_to_one", suffixes=("", "_old"))
    if len(joined) != len(v7) or len(joined) != len(current):
        raise ValueError("GD5.2 validation/test keys changed")
    for name in ["actual", "mean_60s", "last_10s", "ewma_60s"]:
        np.testing.assert_allclose(joined[name], joined[f"{name}_old"], rtol=1e-9, atol=1e-9)
    return dict(legacy_rows=len(old), gd52_rows=len(joined), gd52_forecasts=len(joined)*3)


def metrics(predictions, per_camera=False):
    keys = ["protocol","split","minutes","target"]
    if per_camera:
        keys.append("camera_id")
    rows = []
    for group, frame in predictions.groupby(keys, sort=False):
        for method in METHODS:
            row = dict(zip(keys,group))
            row.update(method=method, samples=len(frame), origins=frame.target_start_tick.nunique(),
                       **errors(frame.actual, frame[method]))
            for ref in ["mean_60s", "gru"]:
                baseline = errors(frame.actual, frame[ref])["MAE"]
                row[f"gain_vs_{ref}_pct"] = 100*(1-row["MAE"]/baseline) if baseline > 0 else None
            rows.append(row)
    return pd.DataFrame(rows)


def run(root):
    root.mkdir(parents=True, exist_ok=True)
    if not (root/"before.json").is_file():
        snapshot(root)
    dest = root/"results"
    dest.mkdir(exist_ok=False)
    torch.set_num_threads(1)
    archive = LEGACY/"series/gru.pt"
    if digest(archive) != read(root/"before.json")[archive.relative_to(RUNS.parents[1]).as_posix()]:
        raise ValueError("Archived checkpoint changed")
    datasets = []
    fitted, configs = {}, []
    for protocol, minutes, parts, bins, excluded in prepare():
        print("Fitting", protocol, minutes, "min", flush=True)
        train, val = parts["train"], parts["val"]
        folder = dest/f"{protocol}_{minutes}m"
        folder.mkdir()
        if protocol not in fitted:
            fitted[protocol] = arima_fit(bins)
            save(dest/f"{protocol}_arima.json", fitted[protocol])
        arimas = fitted[protocol]["models"]
        if protocol == "legacy":
            checkpoint = archive
            epoch = read(LEGACY/"series/metrics.json")["gru_epoch"]
        else:
            epoch = train_gru(train, val, bins, folder)
            checkpoint = folder/"gru.pt"
        val_gru = gru_predict(checkpoint, val)
        cfg = dict(protocol=protocol, minutes=minutes, gru_epoch=epoch, gru_sha256=digest(checkpoint),
                   gru_source="frozen" if protocol == "legacy" else "new", excluded_unpaired=excluded,
                   samples={k:len(b.x) for k,b in parts.items()}, targets={})
        for col, target in enumerate(TARGETS):
            cfg["targets"][target] = fit_target(train, val, minutes, col, arimas, val_gru[:,col], folder)
        save(folder/"selection.json", cfg)
        configs.append(cfg)
        datasets.append((protocol,minutes,parts,checkpoint,folder))
    # All choices are frozen before the first evaluation on the test targets.
    predictions = []
    for protocol,minutes,parts,checkpoint,folder in datasets:
        cfg = read(folder/"selection.json")
        arimas = read(dest/f"{protocol}_arima.json")["models"]
        for split in ["val","test"]:
            predictions.append(predict(parts[split], minutes, cfg, arimas, checkpoint, folder))
    frame = pd.concat(predictions, ignore_index=True)
    references = check_references(frame)
    scores = metrics(frame)
    per_camera = metrics(frame, per_camera=True)
    for filename, data in [("predictions", frame), ("scores", scores), ("by_camera", per_camera)]:
        data.to_csv(dest/f"{filename}.csv", index=False, mode="x")
    report = dict(versions={k:version(k) for k in ("torch","lightgbm","statsmodels","numpy","pandas","scipy","patsy")},
                  history_bins=6, seconds_per_bin=10, references=references, configurations=configs,
                  components=list(BASE), method_order=list(METHODS), metrics=scores.to_dict("records"))
    save(dest/"report.json", report)
    print(scores[scores.split=="test"].pivot(index=["protocol","minutes","target"], columns="method",
                                            values="MAE").round(4).to_string(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    run(parser.parse_args().out)
