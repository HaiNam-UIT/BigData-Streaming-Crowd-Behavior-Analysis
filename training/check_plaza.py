"""Probe whole-image detectors on the same raw Plaza frames and zone count labels."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import yaml

from training.series import errors


def run(root, candidate, out, device):
    from ultralytics import YOLO

    gt = root / "data/own_data/plaza_01/session_001/annotations/gt_v1"
    config = yaml.safe_load((gt / "geometry.yaml").read_text(encoding="utf8"))
    zones = {z["camera_id"]: np.array(z["polygon"], np.int32) for z in config["zones"]}
    manifest = pd.read_csv(gt / "manifest.csv")
    labels = pd.read_csv(gt / "zone_occupancy_gt.csv")
    table = manifest[manifest.frames == 1].merge(labels[["file", "ground_truth_occupancy"]],
                                                on="file", validate="one_to_one").sort_values(
                                                    ["camera_id", "frame_id"]).reset_index(drop=True)
    if len(table) != 210 or table.ground_truth_occupancy.isna().any():
        raise ValueError("Need all 210 labels")
    detectors = {"pretrained": YOLO(str(root / "artifacts/models/yolo11n.pt")),
                 "fine_tuned": YOLO(str(candidate))}
    for cam, group in table.groupby("camera_id"):
        cap = cv2.VideoCapture(str(root / group.source.iloc[0]))
        images = []
        try:
            for frame in group.frame_id:
                cap.set(cv2.CAP_PROP_POS_FRAMES, frame)
                ok, image = cap.read()
                if not ok:
                    raise ValueError(f"Cannot read {cam} {frame}")
                images.append(cv2.resize(image, (960, 540), interpolation=cv2.INTER_AREA))
        finally:
            cap.release()
        for name, detector in detectors.items():
            counts = []
            for start in range(0, len(images), 4):
                batch = detector.predict(images[start:start+4], classes=[0], imgsz=960, iou=.5,
                                         conf=.30, max_det=300, device=device, verbose=False)
                for result in batch:
                    counts.append(sum(cv2.pointPolygonTest(zones[cam], (float((x1+x2)/2), float(y2)),
                                                           False) >= 0
                                      for x1, _, x2, y2 in result.boxes.xyxy.cpu().numpy()))
            table.loc[group.index, name] = counts
        print(cam, flush=True)
    out.mkdir(exist_ok=True, parents=True)
    table["split"] = np.where(table.tick < 10000, "calibration", "test")
    table.to_csv(out/"photos.csv", index=False)
    report = {split: {name: errors(group.ground_truth_occupancy.to_numpy(), group[name].to_numpy())
                      for name in detectors} for split, group in table.groupby("split")}
    (out/"metrics.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--candidate", type=Path, default=Path("artifacts/runs/train_v1/yolo_cpu/fine_tune/weights/best.pt"))
    p.add_argument("--out", type=Path, default=Path("artifacts/runs/train_v1/plaza_check"))
    p.add_argument("--device", default="cpu")
    run(**vars(p.parse_args()))
