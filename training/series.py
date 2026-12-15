"""Train a one-minute GRU forecaster and a window-level reconstruction model."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn

FEATURES = ["occupancy", "IN", "OUT", "FORWARD", "REVERSE"]
TARGETS = ["mean_occupancy", "flow_crossings"]
H = 6


def build_splits(df):
    """Whole input and future window must lie in the same chronological split."""
    axis = sorted(df.start_tick.unique())
    if len(axis) < 60 or not np.all(np.diff(axis) == 100):
        raise ValueError("Expected consecutive 10 s bins")
    ends = [0, int(.6*len(axis)), int(.8*len(axis)), len(axis)]
    result = {}
    for name, start, end in zip(["train", "val", "test"], ends, ends[1:]):
        past, future, keys, windows, window_keys = [], [], [], [], []
        for cam, rows in df.groupby("camera_id"):
            segment = rows.set_index("start_tick").reindex(axis).iloc[start:end]
            values = segment[FEATURES].to_numpy(dtype=np.float32)
            for i in range(len(values)):
                if np.isfinite(values[i]).all():
                    windows.append(values[i])
                    window_keys.append((cam, segment.index[i]))
                block = values[i:i+2*H]
                if len(block) != 2*H or not np.isfinite(block).all():
                    continue
                past.append(block[:H])
                future.append([block[H:, 0].mean(), block[H:, 3:].sum()])
                keys.append((cam, segment.index[i+H]))
        if not past:
            raise ValueError(f"No complete pairs in {name}")
        result[name] = (np.stack(past), np.array(future), keys, np.stack(windows), window_keys)
    return result


class Forecast(nn.Module):
    def __init__(self):
        super().__init__()
        self.rnn = nn.GRU(len(FEATURES), 16, batch_first=True)
        self.head = nn.Linear(16, 2)

    def forward(self, x):
        return self.head(self.rnn(x)[1][-1])


def autoencoder():
    return nn.Sequential(nn.Linear(5, 8), nn.ReLU(), nn.Linear(8, 2),
                         nn.Linear(2, 8), nn.ReLU(), nn.Linear(8, 5))


def fit(model, train, valid, epochs):
    optimizer = torch.optim.Adam(model.parameters(), lr=.005)
    best = float("inf")
    history = []
    x, y = train
    for epoch in range(1, epochs+1):
        model.train()
        for ids in torch.randperm(len(x)).split(64):
            loss = (model(x[ids]) - y[ids]).square().mean()
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
        model.eval()
        with torch.no_grad():
            score = (model(valid[0]) - valid[1]).square().mean().item()
        history.append(score)
        if score < best:
            best, best_epoch = score, epoch
            state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(state)
    return best_epoch, history


def errors(target, prediction):
    e = target - prediction
    return {"MAE": float(np.abs(e).mean()), "RMSE": float(np.sqrt((e**2).mean()))}


def run(data, out, epochs=60):
    torch.manual_seed(363)
    torch.set_num_threads(2)
    splits = build_splits(pd.read_csv(data))
    out.mkdir(parents=True, exist_ok=True)
    y, windows = splits["train"][1], splits["train"][3]
    mu, sd = windows.mean(0), windows.std(0).clip(min=1e-5)
    ym, ys = y.mean(0), y.std(0).clip(min=1e-5)
    xy, ae = {}, {}
    for key, (x, y, _, bins, _) in splits.items():
        xy[key] = torch.from_numpy((x-mu)/sd), torch.from_numpy((y-ym)/ys)
        ae[key] = (torch.from_numpy((bins-mu)/sd),)*2
    gru, auto = Forecast(), autoencoder()
    ep_g, hist_g = fit(gru, xy["train"], xy["val"], epochs)
    ep_a, hist_a = fit(auto, ae["train"], ae["val"], epochs)
    pd.DataFrame({"epoch": range(1, epochs+1), "gru_val_mse": hist_g,
                  "ae_val_mse": hist_a}).to_csv(out / "history.csv", index=False)
    x, actual, keys, _, _ = splits["test"]
    with torch.no_grad():
        pred = (gru(xy["test"][0]).numpy()*ys+ym).clip(min=0)
        scores = {k: (auto(v[0])-v[0]).square().mean(1).numpy() for k, v in ae.items()}
    baseline = np.stack([x[:, :, 0].mean(1), x[:, :, 3:].sum((1, 2))], axis=1)
    threshold = float(np.quantile(scores["val"], .99))
    report = {"pairs": {s: len(v[0]) for s, v in splits.items()}, "gru_epoch": ep_g,
              "ae_epoch": ep_a, "forecast": {}, "anomaly": {
                  "threshold_val_p99": threshold, "test_windows": len(scores["test"]),
                  "flagged": int((scores["test"] > threshold).sum()),
                  "test_reconstruction_mse": float(scores["test"].mean())}}
    table = pd.DataFrame(keys, columns=["camera_id", "target_start_tick"])
    for i, name in enumerate(TARGETS):
        report["forecast"][name] = {"gru": errors(actual[:, i], pred[:, i]),
                                    "persistence": errors(actual[:, i], baseline[:, i])}
        for column, values in [("target", actual), ("gru", pred), ("persistence", baseline)]:
            table[f"{name}_{column}"] = values[:, i]
    table.to_csv(out / "forecasts.csv", index=False)
    anomalies = pd.DataFrame(splits["test"][4], columns=["camera_id", "start_tick"])
    anomalies["score"] = scores["test"]
    anomalies["flag"] = anomalies.score > threshold
    anomalies.to_csv(out / "anomalies.csv", index=False)
    shared = dict(features=FEATURES, mean=mu.tolist(), scale=sd.tolist())
    torch.save(dict(**shared, weights=gru.state_dict(), targets=TARGETS, history_bins=H,
                    target_mean=ym.tolist(), target_scale=ys.tolist()), out / "gru.pt")
    torch.save(dict(**shared, weights=auto.state_dict(), threshold=threshold), out / "autoencoder.pt")
    (out / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("artifacts/runs/train_v1/plaza_10s.csv"))
    parser.add_argument("--out", type=Path, default=Path("artifacts/runs/train_v1/series"))
    parser.add_argument("--epochs", type=int, default=60)
    run(**vars(parser.parse_args()))
