"""Independently verify published errors, component forecasts and input integrity."""
from __future__ import annotations

import argparse
import itertools
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import torch
from statsmodels.tsa.arima.model import ARIMA

from evaluation.task5_data import LEGACY, TARGETS, digest, prepare, read, save
from evaluation.task5_forecast import check_references
from evaluation.task5_models import BASE, METHODS, gru_predict, lag_features


def check_component_rows(out, frame):
    count = 0
    torch.set_num_threads(1)
    for protocol, minutes, parts, _, _ in prepare():
        folder = out/f"{protocol}_{minutes}m"
        cfg = read(folder/"selection.json")
        checkpoint = LEGACY/"series/gru.pt" if protocol=="legacy" else folder/"gru.pt"
        if digest(checkpoint) != cfg["gru_sha256"]:
            raise ValueError("Checkpoint no longer matches its manifest")
        states = read(out/f"{protocol}_arima.json")["models"]
        for split in ["val","test"]:
            batch = parts[split]
            gru = gru_predict(checkpoint, batch)
            for col, target in enumerate(TARGETS):
                rows = frame[(frame.protocol==protocol) & (frame.minutes==minutes)
                             & (frame.target==target) & (frame.split==split)]
                for field in batch.keys.columns:
                    np.testing.assert_array_equal(rows[field].to_numpy(), batch.keys[field].to_numpy())
                np.testing.assert_allclose(batch.y[:, col], rows.actual)
                params = cfg["targets"][target]
                n = int(params["moving_average"].split("_")[1][:-1])//10
                values = batch.x[:,:,0] if col==0 else batch.x[:,:,3:].sum(2)
                ma = values[:,-n:].mean(1) * (1 if col==0 else 6*minutes)
                np.testing.assert_allclose(ma, rows.moving_average)
                np.testing.assert_allclose(gru[:,col], rows.gru, atol=1e-6)
                model = lgb.Booster(model_file=str(folder/f"{target}.txt"))
                raw = model.predict(lag_features(batch.x, batch.keys.camera_id), num_threads=1)
                np.testing.assert_allclose(np.maximum(raw,0), rows.lightgbm)
                # Direct statsmodels calls on every history, independent of the vectorized path.
                expected = []
                for cam, observed in zip(rows.camera_id, values, strict=True):
                    order = states[target][params["arima"]][cam]
                    fitted = ARIMA(observed, order=tuple(order["order"])).filter(order["params"])
                    bins = np.maximum(fitted.forecast(steps=minutes*6),0)
                    expected.append(bins.mean() if col==0 else bins.sum())
                np.testing.assert_allclose(expected, rows.arima, rtol=1e-6, atol=1e-6)
                comp = rows[list(BASE)].to_numpy()
                weights = np.array([params["weights"][m] for m in BASE])
                np.testing.assert_allclose(comp@weights, rows.ensemble, atol=1e-8)
                np.testing.assert_allclose(comp.mean(1), rows.equal4)
                np.testing.assert_allclose((rows.lightgbm+rows.gru)/2, rows.gru_lightgbm)
                if split=="val":
                    grid = np.array([w for w in itertools.product(range(1,8), repeat=4) if sum(w)==10])/10
                    if len(grid)!=84:
                        raise ValueError("Wrong weight search space")
                    loss = np.abs(comp@grid.T - rows.actual.to_numpy()[:,None]).mean(axis=0)
                    np.testing.assert_allclose(np.abs(rows.ensemble-rows.actual).mean(), loss.min(), atol=1e-9)
                count += len(rows)
    if len(frame)!=count:
        raise ValueError("Extra or missing forecasts")
    return count


def check_scores(out, frame):
    total = 0
    for name in ["scores","by_camera"]:
        table = pd.read_csv(out/f"{name}.csv")
        group = ["protocol","minutes","target","split"] + (["camera_id"] if name=="by_camera" else [])
        saved = table.set_index([*group,"method"], verify_integrity=True)
        matched = 0
        for key, rows in frame.groupby(group):
            for method in METHODS:
                r = saved.loc[(*key,method)]
                err = rows[method]-rows.actual
                np.testing.assert_allclose([r.MAE,r.RMSE],[err.abs().mean(),np.sqrt((err**2).mean())],atol=1e-10)
                if r.samples!=len(rows) or r.origins!=rows.target_start_tick.nunique():
                    raise ValueError("Wrong sample count")
                matched += 1
        if matched!=len(table):
            raise ValueError("Inconsistent metrics table")
        total += matched
    return total


def verify(root):
    out = root/"results"
    frame = pd.read_csv(out/"predictions.csv")
    refs = check_references(frame)
    print("References", refs, flush=True)
    count = check_component_rows(out, frame)
    metrics = check_scores(out, frame)
    print("Verified",count,"targets and",metrics,"MAE/RMSE pairs",flush=True)
    originals = read(root/"before.json")
    after = {p:digest(p) for p in originals}
    if after != originals:
        raise ValueError(f"Originals changed: {[p for p in originals if originals[p] != after[p]][:5]}")
    save(root/"after.json",after)
    verification = dict(references=refs, protected_files=len(after), direct_arima_checks=count,
                        scored_targets=count, forecast_values=count*len(METHODS), metric_pairs=metrics,
                        files={p.relative_to(out).as_posix():digest(p) for p in out.rglob("*") if p.is_file()})
    save(root/"verification.json",verification)
    print(len(after),"unchanged originals",flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    verify(parser.parse_args().out)
