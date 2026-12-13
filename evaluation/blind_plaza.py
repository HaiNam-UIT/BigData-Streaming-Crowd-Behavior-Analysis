"""Second automated reading of clean source frames, without any label CSVs."""
import argparse
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import yaml

DEFAULT = Path("data/own_data/plaza_01/session_001/annotations/gt_v1")


def crossings(points, line, margin):
    """Use observed sides beyond a 3 px dead band, not the production counter."""
    p = np.array([line["x1"], line["y1"]], dtype=float)
    vector = np.array([line["x2"], line["y2"]]) - p
    length = np.linalg.norm(vector)
    normal = np.array([-vector[1], vector[0]]) / length
    if line["inside_side"] == "negative":
        normal *= -1
    labels = ("IN", "OUT") if line["line_type"] == "boundary" else ("FORWARD", "REVERSE")
    last = {}
    for frame, tid, x, y in points:
        pos = np.array([x, y]) - p
        distance = pos @ normal
        if abs(distance) < 3:
            continue
        old = last.get(tid)
        last[tid] = frame, pos, distance
        if old is None:
            continue
        f0, xy, d0 = old
        if distance * d0 >= 0 or frame - f0 > 5:
            continue
        fraction = d0 / (d0 - distance)
        along = (xy + (pos - xy) * fraction) @ vector / length ** 2
        if margin <= along <= 1 - margin:
            yield round(f0 + fraction * (frame - f0)), tid, labels[int(distance < 0)]


def batches(video, start, count):
    video.set(cv2.CAP_PROP_POS_FRAMES, start)
    for offset in range(0, count, 16):
        images = []
        for _ in range(min(16, count - offset)):
            ok, image = video.read()
            if not ok:
                raise ValueError(f"Thiếu frame từ {start + offset}")
            images.append(cv2.resize(image, (960, 540), interpolation=cv2.INTER_AREA))
        yield start + offset, images


def run(gt, out, weights, size):
    from ultralytics import YOLO
    from ultralytics.trackers.bot_sort import BOTSORT
    from ultralytics.utils import ROOT, YAML, IterableSimpleNamespace

    if not weights.is_file():
        raise FileNotFoundError(weights)
    manifest = pd.read_csv(gt / "manifest.csv")
    geometry = yaml.safe_load((gt / "geometry.yaml").read_text(encoding="utf-8"))
    margin = geometry["line_counting"]["margin_ratio"]
    model = YOLO(str(weights))
    options = YAML.load(ROOT / "cfg/trackers/botsort.yaml")
    options["gmc_method"] = None  # fixed cameras
    out.mkdir(parents=True, exist_ok=True)
    for cam, items in manifest.groupby("camera_id"):
        polygon, = [np.array(z["polygon"], np.int32) for z in geometry["zones"]
                    if z["camera_id"] == cam]
        lines = [line for line in geometry["lines"] if line["camera_id"] == cam]
        photos, clips, events = [], [], []
        source, = items.source.unique()
        video = cv2.VideoCapture(source)
        try:
            if not video.isOpened() or video.get(cv2.CAP_PROP_FPS) != 10:
                raise ValueError(source)
            for row in items.sort_values("frame_id").itertuples():
                tracker = BOTSORT(IterableSimpleNamespace(**options)) if row.frames > 1 else None
                points = []
                decoded = 0
                for start, images in batches(video, row.frame_id, row.frames):
                    results = model.predict(images, imgsz=size, conf=0.1, classes=[0], rect=True,
                                            device="cpu", verbose=False)
                    for i, result in enumerate(results):
                        boxes = result.boxes.cpu().numpy()
                        decoded += 1
                        if tracker is None:
                            n = sum(cv2.pointPolygonTest(polygon, (float((a+c)/2), float(d)), False) >= 0
                                    for a, _, c, d in boxes[boxes.conf >= .3].xyxy)
                            photos.append((row.file, cam, row.frame_id, n))
                        else:
                            for a, _, c, d, tid, *_ in tracker.update(boxes, images[i]):
                                points.append((start+i, int(tid), float((a+c)/2), float(d)))
                if decoded != row.frames:
                    raise ValueError(row.file)
                if tracker is not None:
                    clips.append((row.file, cam, decoded))
                    for line in lines:
                        for frame, tid, direction in crossings(points, line, margin):
                            events.append((row.file, cam, frame, frame-row.frame_id,
                                           line["line_id"], direction, tid))
                    print(row.file, decoded, flush=True)
        finally:
            video.release()
        folder = out / cam
        folder.mkdir(exist_ok=True)
        for name, records, fields in [
            ("photos", photos, "file camera_id frame_id count"),
            ("clips", clips, "file camera_id frames"),
            ("events", events, "file camera_id frame_id clip_frame line_id direction track_id"),
        ]:
            pd.DataFrame(records, columns=fields.split()).to_csv(folder / f"{name}.csv", index=False)
        print(cam, len(photos), len(clips), len(events), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gt", type=Path, default=DEFAULT)
    parser.add_argument("--out", type=Path, default=Path("artifacts/runs/gd1_10/blind"))
    parser.add_argument("--weights", type=Path, default=Path("artifacts/models/yolo26n.pt"))
    parser.add_argument("--size", type=int, default=512)
    args = parser.parse_args()
    run(args.gt, args.out, args.weights, args.size)
