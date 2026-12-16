"""Run the Plaza detector on aligned WILDTRACK instants without tracking."""
from hashlib import sha256
import json
from pathlib import Path

import cv2
import numpy as np

from ai_service.config import DEFAULT_CONFIG_PATH, load_yaml
from ai_service.preprocessing import ReplayTimeline
from ai_service.server import load_detector
from spatial.plaza import CAMERAS, ROOT

OUT = ROOT / "artifacts/runs/gd43"
TICKS = range(0, 2000, 5)


def collect(detector, path, clock):
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 2])
    frames, pending = {}, []

    def flush():
        outputs = detector.detect_batch([im for _, im in pending])
        for (tick, _), boxes in zip(pending, outputs, strict=True):
            frames[tick] = [[(left + right) / 2, bottom]
                            for box in boxes for left, _, right, bottom in [box.xyxy]]
        pending.clear()

    try:
        if not cap.isOpened() or cap.get(cv2.CAP_PROP_FPS) != clock.fps:
            raise ValueError(path)
        index = 0
        for tick in TICKS:
            target = clock.source_frame(tick)
            if target is None or target < index:
                raise ValueError((tick, target))
            while index <= target:
                if not cap.grab():
                    raise EOFError((path, index))
                index += 1
            ok, image = cap.retrieve()
            if not ok or image.shape != (1080, 1920, 3) or round(cap.get(1)) != index:
                raise ValueError((path, target))
            pending.append((tick, cv2.resize(image, (960, 540), interpolation=cv2.INTER_AREA)))
            if len(pending) == 4:
                flush()
        if pending:
            flush()
    finally:
        cap.release()
    return frames


def main():
    cfg = load_yaml(ROOT / "producer/video_sources.yaml")
    files = {row["camera_id"]: ROOT / row["file"] for row in cfg["cameras"]}
    OUT.mkdir(parents=True, exist_ok=True)
    detector = load_detector(DEFAULT_CONFIG_PATH)
    detector.detect(np.zeros((540, 960, 3), np.uint8), camera_id="warmup")
    model = ROOT / load_yaml(DEFAULT_CONFIG_PATH)["paths"]["model_path"]
    result = dict(model=model.name, sha256=sha256(model.read_bytes()).hexdigest(),
                  device=detector.model_device, cameras={})
    print(result, flush=True)
    for cam in CAMERAS:
        frames = collect(detector, files[cam], ReplayTimeline.from_config(cfg["timeline"], cam))
        result["cameras"][cam] = frames
        print(cam, len(frames), sum(map(len, frames.values())), flush=True)
    (OUT / "feet.json").write_text(json.dumps(result, allow_nan=False), encoding="utf8")


if __name__ == "__main__":
    main()
