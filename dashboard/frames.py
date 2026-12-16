"""Build a local preview at the final observed tick of each GD6.1 window."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import yaml

from ai_service.preprocessing import ReplayTimeline
from spatial.plaza import ROOT

PREVIEWS = Path(__file__).parent / "static/plaza"


def targets(config, cam):
    clock = ReplayTimeline.from_config(config, cam)
    return {clock.source_frame(t): t for t in
            (min(start + 100, clock.ticks) - 1 for start in range(0, clock.ticks, 100))
            if clock.source_frame(t) is not None}


def generate(source, timeline):
    cam = source["camera_id"]
    frames = targets(timeline, cam)
    folder = PREVIEWS / cam
    folder.mkdir(parents=True, exist_ok=True)
    video = cv2.VideoCapture(str(ROOT / source["file"]), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 3])
    try:
        if not video.isOpened() or video.get(cv2.CAP_PROP_FPS) != timeline["fps"]:
            raise ValueError(f"Check source video for {cam}")
        for index in range(max(frames) + 1):
            if not video.grab():
                raise ValueError(f"{cam} missing frame {index}")
            if index not in frames:
                continue
            ok, frame = video.retrieve()
            if not ok:
                raise ValueError(f"{cam} cannot decode frame {index}")
            thumb = cv2.resize(frame, (800, 450), interpolation=cv2.INTER_AREA)
            path = folder / f"{frames[index]}.jpg"
            if not cv2.imwrite(str(path), thumb, [cv2.IMWRITE_JPEG_QUALITY, 84]):
                raise OSError(path)
    finally:
        video.release()
    print(cam, len(frames), flush=True)


if __name__ == "__main__":
    cfg = yaml.safe_load((ROOT / "producer/video_sources.yaml").read_text(encoding="utf8"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda src: generate(src, cfg["timeline"]), cfg["cameras"]))
