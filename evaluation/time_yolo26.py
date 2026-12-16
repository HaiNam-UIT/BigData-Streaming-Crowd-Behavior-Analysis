"""Pair detector and ByteTrack timings on 7 synchronised Plaza streams in memory."""
import argparse
import json
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

import cv2
import numpy as np
import pandas as pd
import yaml

from ai_service.preprocessing import ReplayTimeline
from evaluation.benchmark_plaza_models import CAMERAS, OPTIONS, frames, load
from evaluation.tune_yolo26 import GRID, TUNING


def sample(start=4670, count=40):
    cfg = yaml.safe_load(Path("producer/video_sources.yaml").read_text(encoding="utf8"))
    sources = {r["camera_id"]: r["file"] for r in cfg["cameras"]}
    groups = [[] for _ in range(count)]
    for name in CAMERAS:
        clock = ReplayTimeline.from_config(cfg["timeline"], name)
        indices = [clock.source_frame(i) for i in range(start, start+count)]
        if None in indices or indices != list(range(indices[0], indices[0]+count)):
            raise ValueError("Expected continuous camera coverage")
        for f, image in frames(sources[name], [(indices[0], indices[-1]+1)]):
            groups[f-indices[0]].append(image)
    if not all(len(group) == len(CAMERAS) for group in groups):
        raise ValueError("Incomplete input batch")
    return groups


def benchmark(dest):
    import torch
    from ultralytics.engine.results import Boxes
    from ultralytics.trackers.byte_tracker import BYTETracker
    torch.set_num_threads(3)
    cv2.setNumThreads(1)
    selected = json.loads((dest/"selection.json").read_text(encoding="utf8"))
    chosen, = [setting for setting in GRID if setting.name == selected["name"]]
    if (chosen.tracker() != selected["tracker"] or chosen.conf != selected["conf_threshold"]
            or chosen.iou != selected["iou_threshold"]):
        raise ValueError("Selection changed")
    inputs = sample()
    model = load("yolo26n")
    pair = list(dict.fromkeys([GRID[0], chosen]))
    # Prime both paths before measuring either one, including the first CUDA allocations.
    for setting in pair:
        for batch in inputs:
            model.predict(batch, **dict(OPTIONS, conf=setting.conf, iou=setting.iou))
    torch.cuda.synchronize()
    rows = []
    for repeat in range(4):
        for setting in pair[::1 if repeat % 2 == 0 else -1]:
            cfg = SimpleNamespace(**setting.tracker())
            trackers = [BYTETracker(cfg) for _ in CAMERAS]
            opts = dict(OPTIONS, conf=setting.conf, iou=setting.iou)
            for i, batch in enumerate(inputs):
                torch.cuda.synchronize()
                tic = perf_counter()
                results = model.predict(batch, **opts)
                boxes = [r.boxes.data.cpu().numpy().astype(np.float32) for r in results]
                torch.cuda.synchronize()
                predicted = perf_counter()
                sizes = [len(tr.update(Boxes(arr, (540, 960))))
                         for tr, arr in zip(trackers, boxes, strict=True)]
                done = perf_counter()
                if not model.predictor.model.fp16 or model.predictor.model.end2end:
                    raise ValueError("Unexpected inference mode")
                if i >= 10:
                    rows.append(dict(name=setting.name, repeat=repeat+1, tick=4670+i,
                                     det_ms=(predicted-tic)*1000, total_ms=(done-tic)*1000,
                                     detections=sum(map(len, boxes)), tracks=sum(sizes)))
            print(repeat+1, setting.name, flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(dest/"paired_speed.csv", index=False)
    for name, group in df.groupby("name"):
        for stage in ("det_ms", "total_ms"):
            ms = group[stage]
            print(name, stage, "FPS, p50, p95:", round(7000/ms.mean(), 2),
                  round(ms.median(), 2), round(ms.quantile(.95), 2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=TUNING)
    benchmark(parser.parse_args().out)
