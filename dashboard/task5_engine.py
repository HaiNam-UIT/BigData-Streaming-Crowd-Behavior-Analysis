"""Read-only Task 5 inference for the extended Plaza dashboard."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from threading import RLock

import lightgbm as lgb
import numpy as np
import torch

from ai_service.config import REPO_ROOT
from evaluation.task5_data import CAMERAS, TARGETS, digest, read
from evaluation.task5_models import BASE, arima_one, combine, lag_features, moving
from training.series import FEATURES, Forecast

DEFAULT = REPO_ROOT / "artifacts/runs/task5_forecast_20261223_1615"
HORIZONS = (1, 3, 5)
METHODS = (*BASE, "gru_lightgbm", "equal4", "ensemble", "last_10s", "ewma_60s")
DIRECTIONS = ("IN", "OUT", "FORWARD", "REVERSE")


def segment(tick: int, replay: bool) -> str:
    if not replay:
        return "live"
    return "train" if tick < 12600 else "val" if tick < 16800 else "test"


def histories(camera, replay, first=0):
    """Only the previous six consecutive full bins from one split are eligible."""
    rows = camera["rows"]
    past = []
    previous = None
    for i in range(max(0, first-5), len(rows)):
        row = rows[i]
        t = row["start_tick"]
        part = segment(t, replay)
        if previous != (part, t-100):
            past.clear()
        previous = part, t
        directions = row.get("confirmed", row)
        fields = [row["occupancy"], *(directions.get(d) for d in DIRECTIONS)]
        if (row["valid_ticks"] != 100 or row["source_ticks"] != 100 or row["last"] != t+99
                or row.get("status") == "NO_DATA" or any(x is None for x in fields)):
            past.clear()
        else:
            past.append(fields)
            past = past[-6:]
        if i >= first:
            row["segment"] = part
            row["historySize"] = len(past)
            row.pop("predictions", None)
            if len(past) == 6:
                yield row, tuple(past)


class Models:
    """Load the frozen V7 models once. No fitting, test labels or prediction CSV here."""
    def __init__(self, directory: Path = DEFAULT):
        self.lock = RLock()
        self.root = directory / "results"
        files = read(directory/"verification.json")["files"]
        def checked(name):
            p = self.root / name
            if not p.is_file() or digest(p) != files[name]:
                raise ValueError(f"Unverified Task 5 model: {name}")
            return p
        torch.set_num_threads(1)
        self.arima = read(checked("v7_arima.json"))["models"]
        self.models = {}
        for h in HORIZONS:
            prefix = f"v7_{h}m/"
            cfg = read(checked(prefix+"selection.json"))
            pt = checked(prefix+"gru.pt")
            if (cfg["minutes"],cfg["protocol"],cfg["gru_sha256"]) != (h,"v7",digest(pt)):
                raise ValueError("Incompatible forecast horizon")
            state = torch.load(pt, weights_only=True, map_location="cpu")
            if state["features"] != FEATURES or state["targets"] != TARGETS or state["history_bins"] != 6:
                raise ValueError("Unexpected GRU input contract")
            net = Forecast()
            net.load_state_dict(state["weights"])
            scales = [torch.tensor(state[k], dtype=torch.float32)
                      for k in ("mean","scale","target_mean","target_scale")]
            trees = [lgb.Booster(model_file=str(checked(prefix+target+".txt"))) for target in TARGETS]
            self.models[h] = cfg["targets"], net.eval(), scales, trees

    @lru_cache(maxsize=128)
    def coefficients(self, h, target, order, camera):
        # Reuse the affine forecast of the frozen, gap-free six-bin ARIMA filter.
        params = self.arima[target][order][camera]
        origin = arima_one(params, np.zeros(6), 6*h)
        basis = np.stack([arima_one(params, v, 6*h)-origin for v in np.eye(6)])
        return basis, origin

    def predict(self, x, cameras):
        x = np.asarray(x, dtype=float)
        if (not len(cameras) or x.shape != (len(cameras), 6, 5) or not np.isfinite(x).all()
                or (x < 0).any() or not set(cameras)<=set(CAMERAS)):
            raise ValueError("Invalid forecast history")
        with self.lock, torch.inference_mode():
            matrix = lag_features(x, cameras)
            groups = {c:np.flatnonzero(np.asarray(cameras)==c) for c in set(cameras)}
            result = [{} for _ in cameras]
            for h,(targets, net, (mu, sd, ym, ys), trees) in self.models.items():
                inp = (torch.tensor(x,dtype=torch.float32)-mu)/sd
                gru = (net(inp)*ys+ym).clamp_min(0).numpy().astype(float)
                values = []
                for col, target in enumerate(TARGETS):
                    cfg = targets[target]
                    ma = moving(x,h,col)
                    observed = x[:,:,0] if col==0 else x[:,:,3]+x[:,:,4]
                    ar = np.empty(len(x))
                    for camera, ids in groups.items():
                        basis, origin = self.coefficients(h, target, cfg["arima"], camera)
                        bins = np.maximum(observed[ids] @ basis + origin,0)
                        ar[ids] = bins.mean(1) if col==0 else bins.sum(1)
                    tree = trees[col].predict(matrix, validate_features=True, num_threads=1)
                    v = dict(moving_average=ma[cfg["moving_average"]], arima=ar, lightgbm=tree.clip(0),
                             gru=gru[:,col], last_10s=ma["last_10s"], ewma_60s=ma["ewma_60s"])
                    v.update(combine(v,cfg["weights"]))
                    values.append(v)
                paired = np.stack([np.column_stack([v[m] for v in values]) for m in METHODS], axis=1)
                if not np.isfinite(paired).all():
                    raise ValueError("Non-finite forecast")
                for row, forecasts in zip(result, paired.tolist(), strict=True):
                    row[str(h)] = dict(zip(METHODS, forecasts, strict=True))
        return result

    def annotate(self, cameras, *, replay, first=0):
        rows, inputs, names = [], [], []
        for cam in cameras:
            for row, x in histories(cam, replay, first):
                rows.append(row)
                inputs.append(x)
                names.append(cam["name"])
        if rows:
            for row, pred in zip(rows,self.predict(inputs,names),strict=True):
                row["predictions"] = pred
