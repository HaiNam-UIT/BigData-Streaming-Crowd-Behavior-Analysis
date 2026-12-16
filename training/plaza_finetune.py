"""Reproduce the Plaza V7 transfer run on a frozen copy of the reviewed data."""
import argparse
import json
from hashlib import sha256
from pathlib import Path


def validate_snapshot(data):
    import yaml

    config = yaml.safe_load((data / "data.yaml").read_bytes())
    if config != {"names": ["person"], **{s: f"images/{s}" for s in ("train", "val", "test")}}:
        raise ValueError("Unexpected dataset paths or classes")
    lock = json.loads((data / "lock.json").read_bytes())
    rows = list(lock["items"].values())
    if len(rows) != 280 or len({r["sha256"] for r in rows}) != len(rows):
        raise ValueError("Unexpected image count or duplicate image")
    for key, row in lock["items"].items():
        if (row["file"] != f"images/{row['split']}/{key}.jpg"
                or row["label"] != f"labels/{row['split']}/{key}.txt"
                or row["camera"] != key.split("_")[0]):
            raise ValueError(key)
    if min(abs(a["tick"] - b["tick"]) for a in rows for b in rows if a["split"] != b["split"]) < 112:
        raise ValueError("Insufficient temporal separation")
    for split, count in (("train", 196), ("val", 42), ("test", 42)):
        selected = [r for r in rows if r["split"] == split]
        if len(selected) != count or any(
            sum(r["camera"] == f"CAM{i:02d}" for r in selected) != count // 7 for i in range(1, 8)
        ):
            raise ValueError(split)
        for folder, field, digest in (("images", "file", "sha256"), ("labels", "label", "label_sha256")):
            actual = {f.relative_to(data).as_posix() for f in (data / folder / split).rglob("*") if f.is_file()}
            if actual != {r[field] for r in selected}:
                raise ValueError(f"Unexpected files in {folder}/{split}")
            for row in selected:
                if sha256((data / row[field]).read_bytes()).hexdigest() != row[digest]:
                    raise ValueError(row[field])
    return lock


def train(data, weights, out, epochs=20, size=960, batch=2):
    import torch
    import ultralytics
    from ultralytics import YOLO

    validate_snapshot(data)
    if (out / "fine_tune").exists():
        raise FileExistsError(out)
    out.mkdir(parents=True, exist_ok=True)
    config = dict(data=str((data / "data.yaml").resolve()), imgsz=size, batch=batch, device=0,
                  workers=0, project=str(out.resolve()), name="fine_tune", seed=363, patience=6,
                  max_det=500, epochs=epochs, optimizer="AdamW", lr0=0.0005, nbs=16,
                  freeze=10, warmup_epochs=2, rect=True, mosaic=0, mixup=0, close_mosaic=0,
                  plots=False, amp=True, cache=False, verbose=False)
    meta = dict(ultralytics=ultralytics.__version__, torch=torch.__version__,
                gpu=torch.cuda.get_device_name(0), weights_sha256=sha256(weights.read_bytes()).hexdigest(),
                lock_sha256=sha256((data / "lock.json").read_bytes()).hexdigest(), config=config)
    (out / "run.json").write_text(json.dumps(meta, indent=2), encoding="utf8")
    model = YOLO(str(weights.resolve()))
    model.train(**config)
    print("Selected by validation:", model.trainer.best)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--weights", type=Path, default=Path("artifacts/models/yolo26n.pt"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--size", type=int, default=960)
    parser.add_argument("--batch", type=int, default=2)
    train(**vars(parser.parse_args()))
