"""Sample complete MOT20 sequences into disjoint splits for detection and counting."""
import argparse
from configparser import ConfigParser
from pathlib import Path

import cv2
import pandas as pd
import yaml

SPLITS = {"train": ["MOT20-01", "MOT20-03"], "val": ["MOT20-02"], "test": ["MOT20-05"]}


def box(x, y, w, h, width, height):
    # MOTChallenge uses one-based top left coordinates.
    left, top = max(0, x-1), max(0, y-1)
    right, bottom = min(width, x-1+w), min(height, y-1+h)
    if right <= left or bottom <= top:
        return None
    return ((left+right)/(2*width), (top+bottom)/(2*height),
            (right-left)/width, (bottom-top)/height)


def prepare(source, dest, stride, size):
    if stride < 1 or size < 1:
        raise ValueError("stride and size must be positive")
    if dest.exists() and any(dest.iterdir()):
        raise FileExistsError(f"Choose a new output folder: {dest}")
    records = []
    for split, sequences in SPLITS.items():
        for sub in ("images", "labels"):
            (dest / sub / split).mkdir(parents=True, exist_ok=True)
        for seq in sequences:
            folder = source / seq
            cfg = ConfigParser()
            cfg.read(folder / "seqinfo.ini")
            meta = cfg["Sequence"]
            w, h = meta.getint("imWidth"), meta.getint("imHeight")
            gt = pd.read_csv(folder / "gt/gt.txt", header=None, usecols=range(9))
            people = gt[(gt[6] == 1) & (gt[7] == 1)].groupby(0)
            for f in range(1, meta.getint("seqLength")+1, stride):
                image = cv2.imread(str(folder / meta["imDir"] / f"{f:06d}.jpg"))
                if image is None or image.shape[:2] != (h, w):
                    raise ValueError(f"{seq} frame {f}")
                stem = f"{seq}_{f:06d}"
                rel = f"images/{split}/{stem}.jpg"
                ratio = size / max(w, h)
                scaled = cv2.resize(image, (round(w*ratio), round(h*ratio)), interpolation=cv2.INTER_AREA)
                if not cv2.imwrite(str(dest / rel), scaled):
                    raise OSError(rel)
                lines = []
                if f in people.groups:
                    for row in people.get_group(f).itertuples(index=False, name=None):
                        b = box(*row[2:6], w, h)
                        if b is not None:
                            lines.append("0 " + " ".join(f"{v:.8f}" for v in b))
                (dest / "labels" / split / f"{stem}.txt").write_text("\n".join(lines), encoding="utf-8")
                records.append((rel, split, seq, f, len(lines)))
    counts = pd.DataFrame(records, columns=["image", "split", "sequence", "frame", "count"])
    counts.to_csv(dest / "counts.csv", index=False)
    data = {"train": "images/train", "val": "images/val", "test": "images/test", "names": {0: "person"}}
    (dest / "mot.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    print(counts.groupby("split")["count"].agg(["size", "sum", "mean"]))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=Path("data/public/MOT20/train"))
    p.add_argument("--out", type=Path, default=Path("artifacts/runs/train_v1/mot"))
    p.add_argument("--stride", type=int, default=25)
    p.add_argument("--size", type=int, default=960)
    a = p.parse_args()
    prepare(a.source, a.out, a.stride, a.size)
