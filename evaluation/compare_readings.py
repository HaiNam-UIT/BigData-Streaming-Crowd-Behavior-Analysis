"""Compare two completed readings without assuming either reading is correct."""
import argparse
from pathlib import Path

import pandas as pd

from annotation.store import CLIPS, EVENTS, PHOTOS
from evaluation.blind_plaza import DEFAULT
from evaluation.evaluate_plaza import DIRECTIONS, compare_clip, read_labels


def compare(photos, clips, labels, counts, videos, events):
    keys = ["file", "camera_id", "frame_id"]
    pairs = photos[keys + ["ground_truth_occupancy"]].merge(
        counts[keys + ["count"]], on=keys, validate="one_to_one", how="outer")
    if pairs.isna().any().any() or not (pairs["count"].ge(0) & pairs["count"].mod(1).eq(0)).all():
        raise ValueError("Thiếu ảnh hoặc số đếm không hợp lệ")
    pairs["difference"] = pairs["count"] - pairs.ground_truth_occupancy
    if (len(videos) != len(clips) or set(videos.file) != set(clips.file)
            or not set(events.file).issubset(set(clips.file))):
        raise ValueError("Sai danh sách clip")
    details, totals = [], []
    for c in clips.itertuples():
        v = videos[videos.file == c.file].iloc[0]
        if v.camera_id != c.camera_id or v.frames != c.last_frame - c.frame_id + 1:
            raise ValueError(c.file)
        first = list(labels[labels.file == c.file].itertuples())
        second = list(events[events.file == c.file].itertuples())
        for e in second:
            if not (e.camera_id == c.camera_id and e.frame_id == c.frame_id + e.clip_frame
                    and 0 <= e.clip_frame < v.frames and e.clip_frame % 1 == 0
                    and any(e.line_id == getattr(c, k + "_id") and e.direction in ds
                            for k, ds in DIRECTIONS.items())):
                raise ValueError(f"Sai thông tin lượt qua vạch {e}")
        rows = list(compare_clip(c, first, second, tolerance=5))
        matched = sum(r["result"] == "TP" for r in rows)
        totals.append(dict(file=c.file, camera_id=c.camera_id, matched=matched,
                           first_only=len(first)-matched, second_only=len(second)-matched))
        for row in rows:
            row["result"] = {"TP": "matched", "FN": "first_only", "FP": "second_only"}[row["result"]]
            for key, side in (("gt_frame", "first"), ("pred_frame", "second")):
                f = row.pop(key)
                row[side + "_clip_frame"] = f - c.frame_id if f is not None else None
        details.extend(rows)
    return pairs, pd.DataFrame(totals), pd.DataFrame(details)


def read_human(folder):
    photos = pd.read_csv(folder / PHOTOS)
    clips = pd.read_csv(folder / CLIPS)
    events = pd.read_csv(folder / EVENTS)
    for table in (photos, clips, events):
        names = table.reviewer.astype("string").fillna("").str.strip().str.lower()
        if names.isin(["", "codex-ai", "codex ai", "dot-ai", "chatgpt"]).any() or names.str.startswith("automated_model_").any():
            raise ValueError("Cần người kiểm tra ghi tên cho từng mẫu")
    if not clips.reviewed.eq("yes").all():
        raise ValueError("Còn clip chưa xem xong")
    clips["frames"] = clips.last_frame - clips.frame_id + 1
    return photos.rename(columns={"ground_truth_occupancy": "count"}), clips, events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gt", type=Path, default=DEFAULT)
    parser.add_argument("--blind", type=Path, default=Path("artifacts/runs/gd1_10/blind"))
    parser.add_argument("--human", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    source = read_labels(args.gt, 10000)
    if args.human:
        second = read_human(args.gt / "independent_review")
    else:
        cams = sorted(source[0].camera_id.unique())
        second = [pd.concat([pd.read_csv(args.blind / cam / name) for cam in cams])
                  for name in ("photos.csv", "clips.csv", "events.csv")]
    pairs, totals, details = compare(*source, *second)
    out = args.out or args.blind / ("human_comparison" if args.human else "model_comparison")
    out.mkdir(parents=True, exist_ok=True)
    for name, table in [("photos", pairs), ("clips", totals), ("crossings", details)]:
        table.to_csv(out / f"{name}.csv", index=False, encoding="utf-8-sig", float_format="%.0f")
    stats = pairs.assign(equal=pairs.difference.eq(0)).groupby("camera_id").equal.sum()
    summary = totals.groupby("camera_id")[["matched", "first_only", "second_only"]].sum()
    summary["equal_photos"] = stats
    summary.to_csv(out / "summary.csv", encoding="utf-8-sig")
    print(summary)
    print(summary.sum())
    print("Mức đồng thuận giữa hai lượt đọc, chưa xác định bên nào đúng.")


if __name__ == "__main__":
    main()
