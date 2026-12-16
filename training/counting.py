"""Whole-frame MOT20 pedestrian count regression from images and scalar labels."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import torch
from torch import nn

from training.series import errors


def counter():
    return nn.Sequential(nn.Conv2d(3, 16, 5, stride=2, padding=2), nn.ReLU(), nn.MaxPool2d(2),
                         nn.Conv2d(16, 24, 3, padding=1), nn.ReLU(), nn.MaxPool2d(2),
                         nn.Conv2d(24, 32, 3, padding=1), nn.ReLU(), nn.MaxPool2d(2),
                         nn.Conv2d(32, 1, 1), nn.AdaptiveAvgPool2d(1), nn.Flatten())


def read_image(path):
    image = cv2.imread(str(path))
    if image is None:
        raise ValueError(str(path))
    resized = cv2.resize(image, (224, 144), interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)


def run(data, out, epochs=20, device="cpu"):
    out.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(363)
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    records = pd.read_csv(data / "counts.csv")
    if records.groupby("sequence").split.nunique().max() > 1:
        raise ValueError("Sequence overlap")
    samples = {}
    for split, table in records.groupby("split"):
        x = np.stack([read_image(data / name) for name in table.image])
        x = torch.tensor(x, device=device, dtype=torch.float32).permute(0, 3, 1, 2)/255
        y = torch.tensor(table["count"].values, dtype=torch.float32, device=device)
        samples[split] = x, y
    x, y = samples["train"]
    mean, std = y.mean(), y.std().clamp(min=1.)
    val_x, val_y = samples["val"]
    model = counter().to(device)
    optim = torch.optim.Adam(model.parameters(), lr=.002)
    best, history = float("inf"), []
    for epoch in range(1, epochs+1):
        model.train()
        for ids in torch.randperm(len(x)).split(16):
            imgs = x[ids]
            if torch.rand(()).item() < .5:
                imgs = imgs.flip(3)
            loss = nn.functional.mse_loss(model(imgs).flatten(), (y[ids]-mean)/std)
            optim.zero_grad()
            loss.backward()
            optim.step()
        model.eval()
        with torch.no_grad():
            prediction = (model(val_x).flatten()*std+mean).clamp(min=0)
            mae = float((prediction-val_y).abs().mean())
        history.append((epoch, mae))
        if mae < best:
            best, best_epoch = mae, epoch
            state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    torch.save(dict(weights=state, mean=float(mean), std=float(std), size=[224, 144]), out/"counter.pt")
    model.load_state_dict(state)
    test_x, test_y = samples["test"]
    with torch.no_grad():
        pred = (model(test_x).flatten()*std+mean).clamp(min=0).cpu().numpy()
    actual = test_y.cpu().numpy()
    report = {"best_epoch": best_epoch, "val_MAE": best, "test_images": len(pred),
              "cnn": errors(actual, pred), "train_mean": errors(actual, np.full_like(pred, float(mean)))}
    pd.DataFrame(history, columns=["epoch", "val_MAE"]).to_csv(out/"history.csv", index=False)
    records[records.split == "test"].assign(prediction=pred).to_csv(out/"test.csv", index=False)
    (out/"metrics.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=Path("artifacts/runs/train_v1/mot"))
    p.add_argument("--out", type=Path, default=Path("artifacts/runs/train_v1/counting"))
    p.add_argument("--epochs", type=int, default=20)
    p.add_argument("--device", default="cpu")
    run(**vars(p.parse_args()))
