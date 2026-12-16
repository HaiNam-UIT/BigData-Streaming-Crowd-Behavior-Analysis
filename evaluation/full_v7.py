"""Run V7 on every source frame with the same inference settings as the GD1 benchmark."""
import json
from hashlib import sha256
from time import perf_counter

import cv2
import numpy as np

from ai_service.config import load_yaml
from evaluation.benchmark_plaza_models import OPTIONS, infer
from spatial.plaza import CAMERAS, ROOT

OUT = ROOT / "artifacts/runs/gd44_v7"
SOURCE = ROOT / "producer/video_sources.yaml"
MODEL = ROOT / "artifacts/models/plaza-yolo26n-v7.pt"


def video_info():
    files = {r["camera_id"]: ROOT / r["file"] for r in load_yaml(SOURCE)["cameras"]}
    if set(files) != set(CAMERAS):
        raise ValueError("Expected seven cameras")
    result = {}
    for cam in CAMERAS:
        path = files[cam]
        cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 2])
        try:
            if (not cap.isOpened() or cap.get(cv2.CAP_PROP_FPS) != 10 or
                    (cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) != (1920, 1080)):
                raise ValueError(path)
            result[cam] = dict(path=path.relative_to(ROOT).as_posix(), frames=int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
                               bytes=path.stat().st_size, mtime_ns=path.stat().st_mtime_ns)
        finally:
            cap.release()
    return result


def main():
    import torch
    import ultralytics
    from ultralytics import YOLO

    torch.set_num_threads(3)
    cv2.setNumThreads(1)
    digest = sha256(MODEL.read_bytes()).hexdigest()
    if digest != json.loads((ROOT / "docs/gd4-3-residual.json").read_bytes())["sha256"]:
        raise ValueError("Wrong V7 checkpoint")
    out = OUT / "detections"
    out.mkdir(parents=True, exist_ok=True)
    info = dict(model=MODEL.name, sha256=digest, gpu=torch.cuda.get_device_name(0),
                torch=str(torch.__version__), ultralytics=ultralytics.__version__, options=OPTIONS,
                batch=12, videos=video_info())
    print(info, flush=True)
    manifest = out / "manifest.json"
    if manifest.exists() and json.loads(manifest.read_bytes()) != info:
        raise ValueError("Different inputs or environment. Use a fresh output directory.")
    manifest.write_text(json.dumps(info, indent=2), encoding="utf8")
    model = YOLO(str(MODEL), task="detect")
    for cam, file in info["videos"].items():
        target = out / (cam + ".npz")
        done = out / (cam + ".json")
        if done.is_file() and target.is_file() and json.loads(done.read_bytes())["sha256"] == sha256(target.read_bytes()).hexdigest():
            print(cam, "verified cache", flush=True)
            continue
        print("Starting", cam, file["frames"], flush=True)
        start = perf_counter()
        infer(model, str(ROOT / file["path"]), [(0, file["frames"])], target)
        seconds = perf_counter() - start
        if not model.predictor.model.fp16:
            raise RuntimeError("Expected FP16")
        with np.load(target) as data:
            if not np.array_equal(data["indices"], np.arange(file["frames"])) or data["sizes"].sum() != len(data["boxes"]):
                raise ValueError("Incomplete detector output")
            result = dict(frames=file["frames"], detections=len(data["boxes"]), seconds=round(seconds, 3),
                          input_sha256=str(data["sha"]), sha256=sha256(target.read_bytes()).hexdigest())
        done.write_text(json.dumps(result, indent=2), encoding="utf8")
        print(cam, result, flush=True)


if __name__ == "__main__":
    main()
