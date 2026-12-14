"""Verify Plaza YOLO annotation inputs, make separate previews and an upload archive."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_STORED

import cv2
import numpy as np
import pandas as pd
import yaml

from ai_service.preprocessing import ReplayTimeline
from evaluation.collect_plaza_dense import CAMERAS, GAP, OUTPUT, QUOTAS, SESSION, available


def check_rows(table, original, cfg):
    valid = available(original)
    sources = {s["camera_id"]: s["file"] for s in cfg["cameras"]}
    if (table.groupby(["camera", "split"]).size().to_dict() !=
            {(cam, part): n for cam in CAMERAS for part, n in QUOTAS.items()}
            or table.isna().any().any() or table.file.duplicated().any()
            or table.sha256.duplicated().any() or (table.tracks < 10).any()
            or (table.overlap < .35).any() or (table.pairs < 1).any()):
        raise ValueError("Invalid counts, repeated samples or invalid ranking")
    for cam, group in table.groupby("camera"):
        clock = ReplayTimeline.from_config(cfg["timeline"], cam)
        if group.tick.sort_values().diff().min() < GAP:
            raise ValueError(f"Repeated scene in {cam}")
        for r in group.itertuples():
            expected = f"images/{r.split}/{cam}_t{r.tick:05d}_f{r.frame:05d}.jpg"
            if (valid.get(r.tick) != r.split or clock.source_frame(r.tick) != r.frame
                    or sources[cam] != r.source or r.file != expected):
                raise ValueError(f"Wrong timeline, source or path: {r.file}")
    splits = {s: table.loc[table.split == s, "tick"].to_numpy() for s in QUOTAS}
    distance = min(int(np.abs(a[:, None]-b).min()) for s, a in splits.items()
                   for t, b in splits.items() if s != t)
    if distance < GAP:
        raise ValueError("Cross-camera split leakage")
    return distance


def verify(out):
    table = pd.read_csv(out/"manifest.csv")
    gt = pd.read_csv(SESSION/"annotations/gt_v1/manifest.csv")
    cfg = yaml.safe_load(Path("producer/video_sources.yaml").read_text(encoding="utf8"))
    distance = check_rows(table, gt, cfg)
    if set(table.file) != {f.relative_to(out).as_posix() for f in (out/"images").rglob("*.jpg")}:
        raise ValueError("Manifest differs from image files")
    review = out/"previews"
    review.mkdir(exist_ok=True)
    per_cam = []
    overview = []
    for cam, group in table.groupby("camera"):
        thumbs = []
        examples = group[group.split == "train"].nlargest(1, "score").index[0]
        for r in group.itertuples():
            data = (out/r.file).read_bytes()
            if sha256(data).hexdigest() != r.sha256:
                raise ValueError(r.file)
            image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            if image is None or image.shape != (1080, 1920, 3):
                raise ValueError(f"Invalid image: {r.file}")
            if r.Index == examples:
                overview.append(caption(image, r, 480))
            thumbs.append(caption(image, r, 320))
        grid = np.vstack([np.hstack(thumbs[i:i+5]) for i in range(0, len(thumbs), 5)])
        save(review/f"{cam}.jpg", grid)
        per_cam.append(dict(camera=cam, n=len(group), min_tracks=int(group.tracks.min()),
                            median_tracks=float(group.tracks.median()), max_tracks=int(group.tracks.max()),
                            median_overlap=round(float(group.overlap.median()), 4),
                            strong_overlap=int((group.overlap >= .60).sum())))
    card = np.full_like(overview[0], (46, 34, 19))
    for y, label in [(90, "PLAZA   /   YOLO26n"), (135, "280 frames   /   7 cameras"),
                     (180, "196 train   42 val   42 test")]:
        cv2.putText(card, label, (40, y), cv2.FONT_HERSHEY_SIMPLEX, .85, (215, 245, 213), 2, cv2.LINE_AA)
    overview.insert(0, card)
    save(review/"overview.jpg", np.vstack([np.hstack(overview[i:i+2]) for i in range(0, 8, 2)]))
    result = dict(images=len(table), unique_sha256=int(table.sha256.nunique()),
                  split_counts=table.split.value_counts().to_dict(), min_split_gap_ticks=distance,
                  min_camera_gap_ticks=int(table.sort_values("tick").groupby("camera").tick.diff().min()),
                  cameras=per_cam)
    (out/"audit.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf8")
    print(result, flush=True)
    return table


def caption(image, row, width):
    thumb = cv2.resize(image, (width, width*9//16), interpolation=cv2.INTER_AREA)
    thumb = cv2.copyMakeBorder(thumb, 0, 29, 0, 0, cv2.BORDER_CONSTANT, value=(46, 34, 19))
    text = f"{row.camera}  {row.tick//600:02d}:{row.tick%600/10:04.1f}  {row.split}  {row.tracks} tracks"
    cv2.putText(thumb, text, (8, len(thumb)-9), cv2.FONT_HERSHEY_SIMPLEX,
                .56 if width > 320 else .44, (238, 245, 247), 1, cv2.LINE_AA)
    return thumb


def save(path, image):
    if not cv2.imwrite(str(path), image, [cv2.IMWRITE_JPEG_QUALITY, 94]):
        raise OSError(path)


def archive(out, table):
    path = out.parent/(out.name+"_unlabeled.zip")
    with ZipFile(path, "x", compression=ZIP_STORED) as z:
        for file in [*table.file, "manifest.csv", "classes.txt", "audit.json"]:
            z.write(out/file, file)
        z.writestr("data.yaml", "train: images/train\nval: images/val\ntest: images/test\nnames:\n  0: person\n")
        for part in QUOTAS:
            z.writestr(f"labels/{part}/", b"")
        z.writestr("README.txt", (
            "Plaza 01 | YOLO26n | 280 ảnh chưa gán nhãn\n"
            "Tạo một tệp labels/<tập>/<tên ảnh>.txt cho mỗi ảnh đã kiểm tra.\n"
            "Mỗi người có một dòng 0 x_center y_center width height, chuẩn hóa về [0,1].\n"
            "Đếm cả người ngoài polygon. Giữ nguyên train, val và test trong manifest.csv.\n"
            "tracks, in_zone, overlap và pairs chỉ dùng để chọn ảnh. Chưa có nhãn hộp chuẩn.\n"
            "Hoàn tất kiểm tra nhãn trước khi huấn luyện. Dùng data.yaml trong thư mục giải nén.\n"
        ).encode("utf8"))
    with ZipFile(path) as z:
        if z.testzip() is not None or len(z.namelist()) != len(table)+8:
            raise ValueError("Archive verification failed")
    print(path, path.stat().st_size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    parser.add_argument("--archive", action="store_true")
    args = parser.parse_args()
    all_images = verify(args.out)
    if args.archive:
        archive(args.out, all_images)
