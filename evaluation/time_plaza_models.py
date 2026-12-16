"""Time seven-camera batches of decoded Plaza photos. No network or video IO in timed region."""
import argparse
import gc
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
import pandas as pd

from evaluation.benchmark_plaza_models import CAMERAS, GT, MODELS, OPTIONS, OUT, frames, load
from evaluation.evaluate_plaza import read_labels


def batches():
    photos, _, _ = read_labels(GT, 10000, final_photos=True)
    # One frame per view per batch, distributed across temporal samples.
    inputs = [[] for _ in range(30)]
    for cam in CAMERAS:
        ph = photos[photos.camera_id == cam].sort_values("frame_id")
        indices = ph.frame_id.tolist()
        for index, (f, image) in enumerate(frames(ph.source.iloc[0], [(i, i+1) for i in indices])):
            if f != indices[index]:
                raise ValueError("Bad input order")
            inputs[index].append(image)
    if not all(len(group) == 7 for group in inputs):
        raise ValueError("Expected 30 full batches")
    return inputs


def time_one(name, precision, inputs, round_id):
    import torch
    gc.collect()
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    model = load(name)
    options = dict(OPTIONS, quantize=precision)

    def predict(group):
        output = model.predict(group, **options)
        return [item.boxes.data.cpu().numpy() for item in output]

    for group in inputs[:5]:
        predict(group)
    if model.predictor.model.fp16 != (precision == 16):
        raise ValueError("Wrong precision")
    torch.cuda.synchronize()
    records = []
    for batch_id, group in enumerate(inputs):
        t = perf_counter()
        boxes = predict(group)
        torch.cuda.synchronize()
        elapsed = perf_counter() - t
        if len(boxes) != len(CAMERAS):
            raise ValueError("Incomplete prediction")
        records.append(dict(model=name, precision=precision, repeat=round_id, batch=batch_id,
                            frames=len(group), elapsed_ms=elapsed*1000,
                            peak_mib=round(torch.cuda.max_memory_allocated()/2**20, 2)))
    print(name, precision, round_id, round(210000/sum(r["elapsed_ms"] for r in records), 2),
          "images/s", flush=True)
    return records


def run(directory, models=MODELS):
    import torch
    torch.set_num_threads(3)
    torch.backends.cudnn.allow_tf32 = False
    cv2.setNumThreads(1)
    directory.mkdir(parents=True, exist_ok=True)
    inputs = batches()
    rows = []
    for i in range(3):
        for precision in (16, 32):
            for name in models[i:] + models[:i]:
                rows.extend(time_one(name, precision, inputs, i+1))
                pd.DataFrame(rows).to_csv(directory/"timings.csv", index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    run(parser.parse_args().out)
