"""Select synchronized, disjoint Plaza time blocks for person-box annotation."""
import argparse
from bisect import bisect_right
from hashlib import sha256
import json
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import yaml

from ai_service.preprocessing import ReplayTimeline

SESSION = Path("data/own_data/plaza_01/session_001")
OUTPUT = SESSION/"annotations/yolo26n_v1"
RUN = Path("artifacts/runs/full_35m_7cam")
CAMERAS = tuple(f"CAM{i:02d}" for i in range(1, 8))
QUOTAS = {"train": 28, "val": 6, "test": 6}
GAP = 40
FIELDS = ["bbox_x1", "bbox_y1", "bbox_x2", "bbox_y2"]


def available(manifest):
    # Exclude the GD1 test period, WILDTRACK reference segment, and the CAM07 gap.
    allowed = np.ones(10000, bool)
    allowed[:2040] = False
    allowed[8338:8419] = False
    allowed[9890:] = False
    for r in manifest.itertuples():
        allowed[max(0, r.tick-GAP):r.tick+r.frames+GAP] = False
    return {int(t): ("test" if 5740 <= t < 6180 else "val" if 7741 <= t < 8150 else "train")
            for t in np.flatnonzero(allowed)}


def measure(boxes):
    """Intersection divided by smaller box area is an occlusion proxy only."""
    w, h = (boxes[:, 2:] - boxes[:, :2]).T
    area = w*h
    delta = np.minimum(boxes[:, None, 2:], boxes[None, :, 2:]) - np.maximum(
        boxes[:, None, :2], boxes[None, :, :2])
    fraction = np.maximum(delta, 0).prod(axis=2)/np.maximum(1, np.minimum(area[:, None], area))
    # Discard edge slivers and tiny fragments for this ranking.
    suitable = (h >= 32) & (w >= 10)
    pair = np.triu(fraction * (suitable[:, None] & suitable), 1)
    return float(pair.max(initial=0)), int((pair >= .35).sum())


def select(pool, count, gap=GAP):
    """Maximum-score fixed-size subset with a minimum per-camera time gap."""
    rows = sorted(pool, key=lambda r: r["tick"])
    ticks = [r["tick"] for r in rows]
    prev = [bisect_right(ticks, t-gap) for t in ticks]
    best = np.full((len(rows)+1, count+1), -np.inf)
    best[:, 0] = 0
    for i, row in enumerate(rows, 1):
        best[i, 1:] = np.maximum(best[i-1, 1:], best[prev[i-1], :-1] + row["score"])
    if not np.isfinite(best[-1, count]):
        raise ValueError(f"Insufficient distinct frames for {count} samples")
    chosen = []
    i = len(rows)
    while count:
        if best[i, count] > best[i-1, count]:
            chosen.append(rows[i-1])
            count -= 1
            i = prev[i-1]
        else:
            i -= 1
    return chosen[::-1]


def candidates(source, timeline, allowed, run):
    name = source["camera_id"]
    clock = ReplayTimeline.from_config(timeline, name)
    lookup = {clock.source_frame(t): t for t in allowed}
    if None in lookup or len(lookup) != len(allowed):
        raise ValueError(f"Unexpected time mapping for {name}")
    folder = run/name
    meta = json.loads((folder/"run_metadata.json").read_text(encoding="utf8"))
    if meta["source"] != source["file"] or meta["info"]["source_fps"] != 10:
        raise ValueError("Source mismatch")
    df = pd.read_csv(folder/"tracking_results.csv", usecols=[
        "frame_id", "zone_id", "track_id", "camera_id", "frame_width", "frame_height", *FIELDS])
    df = df[df.frame_id.isin(lookup)]
    if (not df.camera_id.eq(name).all() or df.duplicated(["frame_id", "track_id"]).any()
            or not (df.frame_width.eq(960) & df.frame_height.eq(540)).all()
            or not np.isfinite(df[FIELDS]).all().all()):
        raise ValueError("Invalid tracking records")
    pool = []
    for frame, group in df.groupby("frame_id"):
        if len(group) < 10:
            continue
        peak, pairs = measure(group[FIELDS].to_numpy())
        if peak < .35:
            continue
        tick = lookup[frame]
        inside = int(group.zone_id.notna().sum())
        score = len(group) + .6*inside + 1.25*min(pairs, 6) + 4*peak
        pool.append(dict(camera=name, tick=tick, frame=int(frame), split=allowed[tick],
                         tracks=len(group), in_zone=inside, overlap=round(peak, 5),
                         pairs=pairs, score=round(score, 5), source=source["file"]))
    return pool


def plan(run=RUN):
    cfg = yaml.safe_load(Path("producer/video_sources.yaml").read_text(encoding="utf8"))
    sources = {r["camera_id"]: r for r in cfg["cameras"]}
    manifest = pd.read_csv(SESSION/"annotations/gt_v1/manifest.csv")
    if (set(sources) != set(CAMERAS) or cfg["timeline"]["fps"] != 10 or
            manifest.frames.value_counts().to_dict() != {1: 210, 600: 21}):
        raise ValueError("Expected the seven-camera GD1 session")
    allowed = available(manifest)
    result = []
    for cam in CAMERAS:
        pool = candidates(sources[cam], cfg["timeline"], allowed, run)
        for split, quota in QUOTAS.items():
            items = [r for r in pool if r["split"] == split]
            print(cam, split, len(items), "eligible", flush=True)
            result.extend(select(items, quota))
    return pd.DataFrame(result).sort_values(["camera", "tick"]).reset_index(drop=True)


def export(table, out):
    if out.exists():
        raise FileExistsError(f"Choose a new directory to protect existing labels: {out}")
    for split in QUOTAS:
        for kind in ("images", "labels"):
            (out/kind/split).mkdir(parents=True)
    for cam, sample in table.groupby("camera"):
        cap = cv2.VideoCapture(sample.source.iloc[0], cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 2])
        try:
            if not cap.isOpened() or cap.get(cv2.CAP_PROP_FPS) != 10:
                raise ValueError(cam)
            for r in sample.itertuples():
                if not cap.set(cv2.CAP_PROP_POS_FRAMES, r.frame):
                    raise OSError((cam, r.frame))
                ok, image = cap.read()
                if (not ok or image.shape != (1080, 1920, 3)
                        or round(cap.get(cv2.CAP_PROP_POS_FRAMES)) != r.frame+1):
                    raise OSError((cam, r.frame))
                file = f"images/{r.split}/{cam}_t{r.tick:05d}_f{r.frame:05d}.jpg"
                ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 97])
                if not ok:
                    raise OSError(file)
                (out/file).write_bytes(data)
                table.loc[r.Index, "file"] = file
                table.loc[r.Index, "sha256"] = sha256(data).hexdigest()
        finally:
            cap.release()
        print(cam, len(sample), "exported", flush=True)
    table.to_csv(out/"manifest.csv", index=False)
    (out/"classes.txt").write_text("person\n", encoding="utf8")
    (out/"data.yaml").write_text(yaml.safe_dump(dict(path=out.resolve().as_posix(),
        train="images/train", val="images/val", test="images/test", names={0: "person"}),
        sort_keys=False), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    parser.add_argument("--run", type=Path, default=RUN)
    args = parser.parse_args()
    export(plan(args.run), args.out)
