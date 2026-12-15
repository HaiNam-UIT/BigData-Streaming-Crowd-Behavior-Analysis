"""Cross-camera retrieval baseline. Requires manually linked identity labels."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from PIL import Image
from torch import nn
from torch.utils.data import DataLoader, Dataset
from torchvision import transforms


def validate(table):
    if (table.empty or table.isna().any().any() or table.image.duplicated().any()
            or set(table.split) != {"train", "val", "test"}):
        raise ValueError("Need a unique crop per row and all three splits")
    if (table.groupby("global_id").split.nunique() > 1).any():
        raise ValueError("Identity overlap between splits")
    if (table.groupby("global_id").camera_id.nunique() < 2).any():
        raise ValueError("Each identity needs two or more cameras")
    for split, group in table.groupby("split"):
        if group.global_id.nunique() < 2:
            raise ValueError("Need multiple identities per split")
        if split == "train":
            if set(group.role) != {"train"}:
                raise ValueError("Expected role=train")
            continue
        if set(group.role) != {"query", "gallery"}:
            raise ValueError("Need query and gallery")
        gallery = group[group.role == "gallery"]
        for q in group[group.role == "query"].itertuples():
            ids = gallery[gallery.camera_id != q.camera_id].global_id
            if not ids.eq(q.global_id).any() or not ids.ne(q.global_id).any():
                raise ValueError("Need cross-camera positives and negatives per query")


class Crops(Dataset):
    def __init__(self, root, table, augment=False):
        self.paths = [root / f for f in table.image]
        self.labels = pd.factorize(table.global_id)[0]
        self.transform = transforms.Compose([
            transforms.Resize((128, 64)), transforms.RandomHorizontalFlip(.5 if augment else 0),
            transforms.ToTensor(), transforms.Normalize([.485, .456, .406], [.229, .224, .225])])

    def __len__(self):
        return len(self.paths)

    def __getitem__(self, i):
        with Image.open(self.paths[i]) as image:
            return self.transform(image.convert("RGB")), int(self.labels[i])


def retrieval(table, features):
    features = nn.functional.normalize(features).cpu().numpy()
    results = []
    for i in np.flatnonzero(table.role.eq("query").to_numpy()):
        q = table.iloc[i]
        valid = (table.role.eq("gallery") & table.camera_id.ne(q.camera_id)).to_numpy()
        order = np.argsort(-(features[valid] @ features[i]), kind="stable")
        hits = table.global_id.to_numpy()[valid][order] == q.global_id
        precision = hits.cumsum() / np.arange(1, len(hits)+1)
        results.append((hits[0], hits[:5].any(), precision[hits].mean()))
    return dict(zip(["Rank1", "Rank5", "mAP"], np.mean(results, axis=0).tolist()))


def encoder():
    from torchvision.models import resnet18
    model = resnet18(weights=None)
    model.fc = nn.Linear(512, 128)
    return model


def run(csv, out, epochs=30, device="cpu"):
    torch.manual_seed(363)
    table = pd.read_csv(csv, dtype=str)
    validate(table)
    out.mkdir(parents=True, exist_ok=True)
    subsets = {s: g.reset_index(drop=True) for s, g in table.groupby("split")}
    loaders = {s: DataLoader(Crops(csv.parent, group, s == "train"), batch_size=32,
                             shuffle=s == "train") for s, group in subsets.items()}
    backbone = encoder().to(device)
    head = nn.Linear(128, subsets["train"].global_id.nunique()).to(device)
    opt = torch.optim.AdamW([*backbone.parameters(), *head.parameters()], lr=.0003)

    @torch.no_grad()
    def score(split):
        backbone.eval()
        embeddings = torch.cat([backbone(x.to(device)).cpu() for x, _ in loaders[split]])
        return retrieval(subsets[split], embeddings)

    best = -1
    for epoch in range(1, epochs+1):
        backbone.train()
        for x, y in loaders["train"]:
            loss = nn.functional.cross_entropy(head(backbone(x.to(device))), y.to(device))
            opt.zero_grad()
            loss.backward()
            opt.step()
        val = score("val")
        if val["mAP"] > best:
            best, best_epoch = val["mAP"], epoch
            state = {k: v.cpu().clone() for k, v in backbone.state_dict().items()}
    torch.save(state, out/"reid.pt")
    backbone.load_state_dict(state)
    report = {"best_epoch": best_epoch, "val_mAP": best, "test": score("test")}
    (out/"metrics.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--csv", type=Path, required=True)
    p.add_argument("--out", type=Path, default=Path("artifacts/runs/train_v1/reid"))
    p.add_argument("--device", default="cpu")
    p.add_argument("--epochs", type=int, default=30)
    run(**vars(p.parse_args()))
