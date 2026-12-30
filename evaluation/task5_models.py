"""Train only on historical measurements. Use six observed bins at each origin."""
from __future__ import annotations

import itertools
import warnings

import lightgbm as lgb
import numpy as np
import pandas as pd
from statsmodels.tsa.arima.model import ARIMA
import torch

from evaluation.task5_data import CAMERAS, save
from training.series import FEATURES, TARGETS, Forecast, fit

SEED = 363
ORDERS = ((1,0,0), (1,0,1), (0,1,1))
BASE = ("moving_average", "arima", "lightgbm", "gru")
METHODS = ("last_10s", "mean_60s", "ewma_60s", *BASE, "gru_lightgbm", "equal4", "ensemble")


def errors(y, p):
    delta = np.asarray(p, dtype=float) - np.asarray(y, dtype=float)
    if delta.ndim != 1 or not len(delta) or not np.isfinite(delta).all():
        raise ValueError("Expected finite errors")
    return dict(MAE=float(np.mean(np.abs(delta))), RMSE=float(np.sqrt(np.mean(delta**2))))


def history(x, col):
    if col == 0:
        return x[:, :, 0]
    return x[:, :, 3] + x[:, :, 4]


def moving(x, minutes, col):
    a = history(x, col)
    factor = 1 if col == 0 else 6*minutes
    weights = (1-2/7)**np.arange(5, -1, -1)
    result = dict(last_10s=a[:, -1]*factor, ewma_60s=np.average(a, axis=1, weights=weights)*factor)
    result.update({f"mean_{n*10}s": a[:, -n:].mean(1)*factor for n in (2,3,6)})
    return result


def lag_features(x, cameras):
    if x.shape != (len(cameras), 6, len(FEATURES)) or not set(cameras) <= set(CAMERAS):
        raise ValueError("Expected six bins per camera")
    table = {}
    for i, name in enumerate([*FEATURES, "flow"]):
        values = x[:, :, i] if i < len(FEATURES) else history(x, 1)
        for lag in range(1, 7):
            table[f"{name}_lag{lag}"] = values[:, -lag]
        for n in (3,6):
            table[f"{name}_mean{n}"] = values[:, -n:].mean(axis=1)
            table[f"{name}_std{n}"] = values[:, -n:].std(axis=1)
        table[f"{name}_delta"] = values[:, -1] - values[:, -2]
        table[f"{name}_trend"] = values[:, 3:].mean(1) - values[:, :3].mean(1)
    for cam in CAMERAS:
        table[cam] = (np.asarray(cameras) == cam).astype(float)
    return pd.DataFrame(table)


def tree_candidates(train, col):
    x = lag_features(train.x, train.keys.camera_id)
    dataset = lgb.Dataset(x, label=train.y[:, col], free_raw_data=False)
    candidates = {}
    for leaves in (5, 12):
        params = dict(objective="regression_l1", learning_rate=.05, num_leaves=leaves,
                      min_data_in_leaf=18, lambda_l2=1.0, seed=SEED, deterministic=True,
                      verbosity=-1, force_col_wise=True, num_threads=1)
        for rounds in (30, 80):
            key = f"leaves{leaves}_rounds{rounds}"
            candidates[key] = lgb.train(params, dataset, num_boost_round=rounds)
    return candidates


def tree_predict(model, batch):
    x = lag_features(batch.x, batch.keys.camera_id)
    return np.maximum(0, model.predict(x, num_threads=1, validate_features=True))


def train_gru(train, val, bins, path):
    if train.split != "train" or val.split != "val":
        raise ValueError("Invalid GRU inputs")
    torch.manual_seed(SEED)
    features = bins[FEATURES].dropna().to_numpy(np.float32)
    y = train.y.astype(np.float32)
    mu, sd = features.mean(0), features.std(0).clip(min=1e-5)
    ym, ys = y.mean(0), y.std(0).clip(min=1e-5)
    def tensors(part):
        return (torch.from_numpy((part.x.astype(np.float32) - mu)/sd),
                torch.from_numpy((part.y.astype(np.float32) - ym)/ys))
    net = Forecast()
    epoch, history = fit(net, tensors(train), tensors(val), 60)
    checkpoint = dict(features=FEATURES, targets=TARGETS, weights=net.state_dict(),
                      mean=mu.tolist(), scale=sd.tolist(), target_mean=ym.tolist(),
                      target_scale=ys.tolist(), history_bins=6)
    with (path/"gru.pt").open("xb") as f:
        torch.save(checkpoint, f)
    save(path/"gru_history.json", dict(seed=SEED, best_epoch=epoch, validation_mse=history))
    return epoch


def gru_predict(checkpoint, batch):
    state = torch.load(checkpoint, map_location="cpu", weights_only=True)
    if (state["features"], state["targets"], state["history_bins"]) != (FEATURES, TARGETS, 6):
        raise ValueError("Incompatible GRU checkpoint")
    net = Forecast()
    net.load_state_dict(state["weights"])
    net.eval()
    with torch.inference_mode():
        x = (torch.tensor(batch.x, dtype=torch.float32) - torch.tensor(state["mean"])) / torch.tensor(state["scale"])
        return (net(x)*torch.tensor(state["target_scale"]) + torch.tensor(state["target_mean"])).clamp_min(0).numpy().astype(float)


def arima_fit(raw):
    """A separate state-space fit per sensor, with missing bins left on the timeline."""
    if "split" in raw and set(raw.split) != {"train"}:
        raise ValueError("ARIMA may only fit on train")
    params, rejected = {}, {}
    for col, task in enumerate(TARGETS):
        params[task] = {}
        for order in ORDERS:
            name = "".join(map(str, order))
            configs = {}
            for cam in CAMERAS:
                group = raw[raw.camera_id == cam].sort_values("start_tick")
                if not np.all(np.diff(group.start_tick) == 100):
                    raise ValueError("Missing time bins must be explicit NaNs")
                z = group.occupancy if col == 0 else group.FORWARD + group.REVERSE
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    model = ARIMA(z.to_numpy(float), order=order).fit(method_kwargs={"maxiter":200})
                if not model.mle_retvals["converged"] or not np.isfinite(model.params).all():
                    rejected[f"{task}_{name}"] = f"Fit did not converge for {cam}"
                    break
                configs[cam] = dict(order=list(order), params=model.params.tolist(),
                                    warnings=sorted(set(str(item.message) for item in caught)))
            if len(configs) == len(CAMERAS):
                params[task][name] = configs
        if not params[task]:
            raise ValueError(f"No converged ARIMA model for {task}")
    return dict(models=params, rejected=rejected)


def arima_one(config, observed, steps):
    # Filter exactly the six available bins. Never propagate hidden state from
    # training, another camera, the previous split, or a future target.
    model = ARIMA(np.asarray(observed, dtype=float), order=tuple(config["order"]))
    fitted = model.filter(np.asarray(config["params"], dtype=float))
    return np.asarray(fitted.forecast(steps=steps), dtype=float)


def arima_predict(configs, batch, minutes, col):
    steps = 6*minutes
    inputs = history(batch.x, col)
    out = np.empty(len(inputs))
    for cam, loc in batch.keys.groupby("camera_id").indices.items():
        cfg = configs[cam]
        # For fixed parameters and no gaps in the six inputs, state-space
        # forecasts are affine. Reuse them for all origins with the same shape.
        origin = arima_one(cfg, np.zeros(6), steps)
        basis = np.stack([arima_one(cfg, e, steps) - origin for e in np.eye(6)])
        forecast = inputs[loc] @ basis + origin
        for i in {0, len(loc)//2, len(loc)-1}:
            np.testing.assert_allclose(forecast[i], arima_one(cfg, inputs[loc[i]], steps),
                                       rtol=1e-6, atol=1e-6)
        forecast = np.maximum(forecast, 0.)
        out[loc] = forecast.mean(axis=1) if col == 0 else forecast.sum(axis=1)
    return out


def choose(val, col, candidates):
    if val.split != "val" or set(val.keys.split) != {"val"}:
        raise ValueError("Selection requires validation rows only")
    table = {k:errors(val.y[:,col], p) for k,p in candidates.items()}
    winner = min(table, key=lambda k:(table[k]["MAE"], table[k]["RMSE"], k))
    return winner, table


def tune_weights(val, col, predictions):
    # A fixed 0.1 grid keeps all four components active. Ties favor balance.
    if val.split != "val" or set(val.keys.split) != {"val"}:
        raise ValueError("Tune on validation only")
    matrix = np.column_stack([predictions[m] for m in BASE])
    scores = []
    for cut in itertools.combinations(range(1,10),3):
        w = np.diff([0,*cut,10])/10
        err = errors(val.y[:,col], matrix@w)
        scores.append((err["MAE"], err["RMSE"], float(w @ w), tuple(w.tolist())))
    return dict(zip(BASE, min(scores)[3]))


def combine(predictions, weights):
    if set(weights) != set(BASE) or min(weights.values()) < .1 or not np.isclose(sum(weights.values()), 1):
        raise ValueError("Invalid weights")
    matrix = np.column_stack([predictions[m] for m in BASE])
    return dict(ensemble=matrix @ np.array([weights[m] for m in BASE]), equal4=matrix.mean(1),
                gru_lightgbm=(predictions["gru"]+predictions["lightgbm"])/2)
