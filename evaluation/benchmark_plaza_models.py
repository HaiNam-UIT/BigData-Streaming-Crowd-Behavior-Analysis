"""Paired GD1 evaluation on Plaza source frames. Run from the repository root."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
import pandas as pd

from evaluation.evaluate_plaza import read_labels, load_geometry

GT = Path("data/own_data/plaza_01/session_001/annotations/gt_v1")
OUT = Path("artifacts/runs/plaza_models")
MODELS = ("yolo11n", "yolo11s", "yolo26n")
V7_MODELS = ("yolo11n", "yolo26n", "yolo26n_v7")
V7_RUN = Path("artifacts/runs/plaza_yolo26n_v7")
CAMERAS = tuple(f"CAM{i:02d}" for i in range(1, 8))
OPTIONS = dict(classes=[0], conf=.30, iou=.50, imgsz=960, max_det=300,
               device="0", quantize=16, verbose=False, rect=True)


def ranges(photos, clips):
    # Fixed tracker warm-up across models. Preserve context on both sides of each clip.
    spans = [(max(0, r.frame_id - 36), r.frame_id + 1) for r in photos.itertuples()]
    spans.extend((max(0, r.frame_id - 36), r.last_frame + 11) for r in clips.itertuples())
    merged = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return merged


def source(photos, clips):
    paths = set(photos.source) | set(clips.source)
    if len(paths) != 1:
        raise ValueError("Expected one source per camera")
    return paths.pop()


def frames(path, spans):
    cap = cv2.VideoCapture(path, cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 2])
    try:
        if not cap.isOpened() or cap.get(cv2.CAP_PROP_FPS) != 10:
            raise ValueError(path)
        for a, b in spans:
            if not cap.set(cv2.CAP_PROP_POS_FRAMES, a):
                raise OSError((path, a))
            for index in range(a, b):
                ok, image = cap.read()
                if (not ok or image.shape != (1080, 1920, 3)
                        or round(cap.get(cv2.CAP_PROP_POS_FRAMES)) != index+1):
                    raise OSError((path, index))
                yield index, cv2.resize(image, (960, 540), interpolation=cv2.INTER_AREA)
    finally:
        cap.release()


def weights(name):
    if name == "yolo26n_v7":
        return V7_RUN / "fine_tune/weights/best.pt"
    path = Path("artifacts/models") / (name + ".pt")
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def load(name):
    from ultralytics import YOLO
    return YOLO(str(weights(name)), task="detect")


def infer(model, path, spans, dest):
    from itertools import islice
    reader = frames(path, spans)
    digest = hashlib.sha256()
    indices, sizes, boxes = [], [], []
    start = perf_counter()
    with ThreadPoolExecutor(1) as pool:
        def batch():
            return list(islice(reader, 12))
        job = pool.submit(batch)
        while group := job.result():
            job = pool.submit(batch)
            outputs = model.predict([item[1] for item in group], **OPTIONS)
            for (i, image), result in zip(group, outputs, strict=True):
                digest.update(image)
                data = result.boxes.data.cpu().numpy().astype(np.float32)
                if data.shape[1] != 6 or not np.isfinite(data).all() or np.any(data[:, 5] != 0):
                    raise ValueError("Unexpected person detections")
                indices.append(i)
                sizes.append(len(data))
                boxes.append(data)
    np.savez(dest, indices=indices, sizes=sizes, boxes=np.concatenate(boxes), sha=digest.hexdigest())
    print(dest, len(indices), round(perf_counter()-start, 2), digest.hexdigest()[:12], flush=True)


def run(directory, models):
    import torch
    import ultralytics
    torch.set_num_threads(3)
    cv2.setNumThreads(1)
    directory.mkdir(parents=True, exist_ok=True)
    photos, clips, _ = read_labels(GT, 10000, final_photos=True)
    load_geometry(GT/"geometry.yaml", Path("configs/geometry.yaml"))
    for name in models:
        model = load(name)
        info = dict(name=name, sha256=hashlib.sha256(weights(name).read_bytes()).hexdigest(),
                    torch=str(torch.__version__), gpu=torch.cuda.get_device_name(0),
                    ultralytics=ultralytics.__version__, options=OPTIONS,
                    end2end=bool(getattr(model.model, "end2end", False)))
        print(info, flush=True)
        sub = directory/name
        sub.mkdir(exist_ok=True)
        for cam in CAMERAS:
            ph, cl = photos[photos.camera_id == cam], clips[clips.camera_id == cam]
            infer(model, source(ph, cl), ranges(ph, cl), sub/f"{cam}.npz")
            if not model.predictor.model.fp16:
                raise RuntimeError("FP16 inference was not enabled")
        (sub/"model.json").write_text(json.dumps(info, indent=2), encoding="utf8")
        del model
        torch.cuda.empty_cache()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--models", choices=(*MODELS, "yolo26n_v7"), nargs="+", default=MODELS)
    args = parser.parse_args()
    run(args.out, args.models)
