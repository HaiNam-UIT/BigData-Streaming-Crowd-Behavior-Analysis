"""Cache two NMS passes over identical YOLO26n predictions on the GD1 benchmark."""
import argparse
import hashlib
from itertools import islice
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from evaluation.benchmark_plaza_models import (
    CAMERAS, GT, OPTIONS, OUT, frames, load, ranges, read_labels, source, weights,
)

TUNING = OUT.parent/"yolo26_tuning"
IOUS = (0.50, 0.65)
MIN_CONF = .10


def cache(dest):
    import torch
    import ultralytics
    from ultralytics.models.yolo.detect import DetectionPredictor

    class PairedPredictor(DetectionPredictor):
        def postprocess(self, preds, img, orig_imgs, **kwargs):
            if self.model.end2end or not self.model.fp16:
                raise RuntimeError("Expected the FP16 detection head with external NMS")
            boxes = preds[0] if isinstance(preds, (tuple, list)) else preds
            if boxes.ndim != 3 or boxes.shape[1] != 84:
                raise ValueError(f"Expected COCO predictions before NMS, got {boxes.shape}")
            self.alternative = super().postprocess(boxes.clone(), img, orig_imgs, iou=IOUS[1])
            return super().postprocess(boxes, img, orig_imgs, iou=IOUS[0])

    torch.set_num_threads(3)
    cv2.setNumThreads(1)
    dest.mkdir(parents=True, exist_ok=True)
    model = load("yolo26n")
    photos, clips, _ = read_labels(GT, 10000, final_photos=True)
    ref = json.loads((OUT/"checks.json").read_text(encoding="utf8"))
    base = json.loads((OUT/"yolo26n/model.json").read_text(encoding="utf8"))
    if (base["sha256"] != hashlib.sha256(weights("yolo26n").read_bytes()).hexdigest()
            or base["options"] != OPTIONS or ultralytics.__version__ != base["ultralytics"]):
        raise ValueError("Model or detector settings differ from the baseline")
    opts = dict(OPTIONS, conf=MIN_CONF)
    print(torch.__version__, torch.cuda.get_device_name(0), opts, flush=True)
    for cam in CAMERAS:
        ph, cl = photos[photos.camera_id == cam], clips[clips.camera_id == cam]
        reader = frames(source(ph, cl), ranges(ph, cl))
        digest = hashlib.sha256()
        indices, arrays = [], {iou: [] for iou in IOUS}
        with ThreadPoolExecutor(1) as pool:
            def batch():
                return list(islice(reader, 12))
            job = pool.submit(batch)
            while group := job.result():
                job = pool.submit(batch)
                res = model.predict([im for _, im in group], predictor=PairedPredictor, **opts)
                for (f, image), a, b in zip(group, res, model.predictor.alternative, strict=True):
                    digest.update(image)
                    indices.append(f)
                    for threshold, result in zip(IOUS, (a, b), strict=True):
                        data = result.boxes.data.cpu().numpy().astype(np.float32)
                        if (data.shape[1] != 6 or not np.isfinite(data).all() or np.any(data[:, 5] != 0)
                                or len(data) >= opts["max_det"]):
                            raise ValueError("Invalid or truncated detections")
                        arrays[threshold].append(data)
        if ref[cam] != {"frames": len(indices), "sha256": digest.hexdigest()}:
            raise ValueError(f"Wrong frames on {cam}")
        for threshold, items in arrays.items():
            path = dest/f"iou{round(100*threshold)}"
            path.mkdir(exist_ok=True)
            np.savez(path/f"{cam}.npz", indices=indices, sizes=[len(item) for item in items],
                     boxes=np.concatenate(items), sha=digest.hexdigest())
        print(cam, len(indices), [sum(map(len, vals)) for vals in arrays.values()], flush=True)
    (dest/"cache.json").write_text(json.dumps(dict(model=base, ious=IOUS, min_conf=MIN_CONF,
                                                   sources=ref), indent=2), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=TUNING)
    cache(parser.parse_args().out)
