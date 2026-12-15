"""Build local Kaggle inputs and an optional archive of the four pilot models."""
import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]


def archive(path, files):
    pairs = list(files)
    for source, name in pairs:
        if not source.is_file():
            raise FileNotFoundError(source)
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as z:
        for source, name in pairs:
            z.write(source, name)
    with ZipFile(path) as z:
        if z.testzip() is not None:
            raise OSError(f"Bad ZIP: {path}")
    print(f"{path}   {len(pairs)} files   {path.stat().st_size:,} bytes")


def package(run, out, mot=False, results=False):
    out.mkdir(exist_ok=True, parents=True)
    code = sorted((ROOT / "training").glob("*.py")) + [ROOT / "training/reid_template.csv"]
    core = [(f, f.relative_to(ROOT)) for f in code]
    archive(out / "se363-core.zip", core + [(run / "plaza_10s.csv", "plaza_10s.csv")])
    if mot:
        entries = [(ROOT / "artifacts/models/yolo11n.pt", "yolo11n.pt")]
        for sub in ["mot/mot.yaml", "mot/counts.csv"]:
            entries.append((run / sub, sub))
        for split in ["train", "val", "test"]:
            images = sorted((run / "mot/images" / split).glob("*.jpg"))
            if not images:
                raise ValueError(f"Empty split {split}")
            for image in images:
                label = run / "mot/labels" / split / (image.stem + ".txt")
                entries.extend([(f, f.relative_to(run)) for f in (image, label)])
        archive(out / "se363-mot.zip", entries)
    if results:
        names = ["yolo_cpu/fine_tune/weights/best.pt", "yolo_cpu/fine_tune/results.csv",
                 "yolo_cpu/metrics.json", "plaza_check/metrics.json", "plaza_check/photos.csv",
                 "counting/counter.pt", "counting/metrics.json", "counting/history.csv",
                 "counting/test.csv", "series/gru.pt", "series/autoencoder.pt", "series/history.csv",
                 "series/forecasts.csv", "series/anomalies.csv", "series/metrics.json"]
        archive(out / "se363-results.zip", [(run / f, f) for f in names] + core)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", type=Path, default=ROOT / "artifacts/runs/train_v1")
    p.add_argument("--out", type=Path, default=ROOT / "artifacts/runs/train_v1/kaggle")
    p.add_argument("--mot", action="store_true", help="Include separate local MOT20 input archive")
    p.add_argument("--results", action="store_true", help="Pack completed CPU experiment")
    package(**vars(p.parse_args()))
