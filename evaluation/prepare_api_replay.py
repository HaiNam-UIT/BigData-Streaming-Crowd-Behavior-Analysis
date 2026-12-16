"""Encode aligned Plaza JPEGs once, outside the timed HTTP measurement."""

import argparse
import csv
from contextlib import closing
from pathlib import Path

import cv2

from ai_service.config import REPO_ROOT, load_yaml
from ai_service.preprocessing import ReplayTimeline, iter_frames

ROOT = REPO_ROOT / "artifacts/runs/gd2_4"


def prepare(directory: Path, start: int, seconds: int):
    cfg = load_yaml(REPO_ROOT / "producer/video_sources.yaml")
    fps = cfg["timeline"]["fps"]
    if start < 0 or seconds <= 0 or (start + seconds) * fps > cfg["timeline"]["ticks"]:
        raise ValueError("Khoảng phát nằm ngoài timeline")
    directory.mkdir(parents=True, exist_ok=True)
    rows = []
    for cam in cfg["cameras"]:
        camera = cam["camera_id"]
        timeline = ReplayTimeline.from_config(cfg["timeline"], camera)
        frames = iter_frames(REPO_ROOT / cam["file"], sample_fps=fps, resize_width=960,
                             skip_seconds=start, timeline=timeline)
        with closing(frames):
            for tick in range(start * fps, (start + seconds) * fps):
                if timeline.source_frame(tick) is None:
                    continue
                packet = next(frames)
                if packet.frame_id != timeline.source_frame(tick):
                    raise RuntimeError(f"Timeline mismatch at {camera}/{tick}")
                name = f"{camera}_{tick}.jpg"
                if not cv2.imwrite(str(directory / name), packet.frame, [cv2.IMWRITE_JPEG_QUALITY, 90]):
                    raise OSError(name)
                rows.append(dict(tick=tick, camera_id=camera, frame_id=packet.frame_id,
                                 timestamp=packet.timestamp.isoformat(), file=name))
        print(camera, len(rows), flush=True)
    with (directory / "manifest.csv").open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda r: (r["tick"], r["camera_id"])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT / "jpeg")
    parser.add_argument("--start", type=int, default=158)
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    prepare(args.directory, args.start, args.seconds)
