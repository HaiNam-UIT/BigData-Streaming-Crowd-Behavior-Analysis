"""Time the CLI detector on the same JPEG files, without HTTP or tracking."""

import argparse
import csv
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np

from ai_service.config import DEFAULT_CONFIG_PATH, load_yaml
from ai_service.detector import PersonDetector
from evaluation.benchmark_detection_api import ROOT, timeline


def run(directory, seconds, out):
    groups = timeline(directory, seconds)
    detector = PersonDetector(load_yaml(DEFAULT_CONFIG_PATH))
    for _, items in groups[:5]:
        for meta, path in items:
            detector.detect(cv2.imread(str(path)), camera_id=meta["camera_id"])
    rows = []
    start = perf_counter()
    for tick, items in groups:
        for meta, path in items:
            before = perf_counter()
            image = cv2.imread(str(path))
            decoded = perf_counter()
            boxes = detector.detect(image, camera_id=meta["camera_id"])
            end = perf_counter()
            rows.append(dict(tick=tick, **meta, boxes=len(boxes), infer_ms=(end - decoded) * 1000,
                             total_ms=(end - before) * 1000))
    elapsed = perf_counter() - start
    stats = dict(device=detector.model_device, model=detector.model_name, frames=len(rows),
                 seconds=elapsed, fps=len(rows) / elapsed)
    for key in ("infer_ms", "total_ms"):
        values = [row[key] for row in rows]
        stats[key] = dict(zip(("p50", "p95"), np.percentile(values, [50, 95]).tolist()))
    out.mkdir(parents=True, exist_ok=True)
    with (out / "direct.csv").open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (out / "direct.json").write_text(json.dumps(stats, indent=2), encoding="utf8")
    print(stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT / "jpeg")
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--out", type=Path, default=ROOT)
    args = parser.parse_args()
    if args.seconds <= 0:
        parser.error("seconds must be positive")
    run(args.directory, args.seconds, args.out)
