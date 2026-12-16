"""GD1.10: compare saved tracks with the synchronized plaza annotation set."""
import argparse
from dataclasses import asdict, fields
import json
from pathlib import Path

import pandas as pd
import yaml

from ai_service.virtual_line import (
    CrossingEvent, LineCountingConfig, assign_zones, count_crossings,
    load_lines_from_dict, load_zones_from_dict,
)

DIRECTIONS = {"boundary": ("IN", "OUT"), "flow": ("FORWARD", "REVERSE")}
WARNING = ("Đối chiếu sơ bộ. Nhãn AI ban đầu dùng chính quỹ đạo đang chấm. "
           "Cần kiểm chứng độc lập trước khi công bố độ chính xác.")


def match_frames(labels, predictions, tolerance):
    """Earliest feasible one-to-one pairs maximize matches for a fixed tolerance."""
    if tolerance < 0:
        raise ValueError("Dung sai phải không âm")
    left, right = iter(sorted(labels)), iter(sorted(predictions))
    a, b = next(left, None), next(right, None)
    while a is not None or b is not None:
        if b is None or (a is not None and a < b - tolerance):
            yield "FN", a, None
            a = next(left, None)
        elif a is None or b < a - tolerance:
            yield "FP", None, b
            b = next(right, None)
        else:
            yield "TP", a, b
            a, b = next(left, None), next(right, None)


def split_samples(samples, cut):
    end = samples.tick + samples.frames - 1
    if ((samples.tick < cut) & (end >= cut)).any():
        raise ValueError("Mốc chia cắt ngang clip")
    return samples.tick.ge(cut).map({False: "calibration", True: "test"})


def read_labels(gt, cut, *, final_photos=False):
    manifest = pd.read_csv(gt / "manifest.csv")
    photo_dir = gt / "final" if final_photos else gt
    photos = pd.read_csv(photo_dir / "zone_occupancy_gt.csv")
    clips = pd.read_csv(gt / "clip_review.csv")
    events = pd.read_csv(gt / "line_crossing_gt.csv")
    manifest["split"] = split_samples(manifest, cut)
    if len(manifest) != 231 or manifest.file.duplicated().any():
        raise ValueError("Manifest phải có 231 tệp khác nhau")
    if not (manifest.fps.eq(10) & manifest.frame_id.ge(0) &
            manifest.last_frame.eq(manifest.frame_id + manifest.frames - 1)).all():
        raise ValueError("Sai fps hoặc frame trong manifest")
    keys = ["file", "camera_id", "zone_id", "frame_id", "tick"]
    for table, length, n in [(photos, 1, 30), (clips, 600, 3)]:
        expected = manifest[manifest.frames == length]
        cols = keys if length == 1 else keys + ["last_frame"]
        joined = table.merge(expected, on=cols, validate="one_to_one")
        if (len(table) != len(joined) or len(joined) != len(expected)
                or table.file.duplicated().any() or table.duplicated(["camera_id", "frame_id"]).any()
                or joined.groupby("camera_id").size().to_dict() != {f"CAM{i:02}": n for i in range(1, 8)}
                or not joined.groupby("camera_id").split.nunique().eq(2).all()):
            raise ValueError(f"Mẫu {length} frame thiếu, trùng, sai manifest hoặc thiếu một tập")
        table["split"] = table.file.map(expected.set_index("file").split)
        table["source"] = table.file.map(expected.set_index("file").source)
    counts = photos.ground_truth_occupancy
    if not (counts.ge(0) & counts.mod(1).eq(0)).all() or not clips.reviewed.eq("yes").all():
        raise ValueError("Còn ảnh chưa đếm, số đếm sai hoặc clip chưa duyệt")
    ordered = clips.sort_values("frame_id")
    if ordered.groupby("camera_id").frame_id.diff().lt(600).any():
        raise ValueError("Clip bị chồng thời gian trong cùng camera")
    by_file = clips.set_index("file")
    for e in events.itertuples():
        c = by_file.loc[e.file]
        if not (e.camera_id == c.camera_id and 0 <= e.clip_frame < 600
                and e.clip_frame % 1 == 0 and e.frame_id == c.frame_id + e.clip_frame
                and e.tick == c.tick + e.clip_frame
                and any(e.line_id == c[k + "_id"] and e.direction in dirs
                        for k, dirs in DIRECTIONS.items())):
            raise ValueError(f"Sai lượt qua vạch tại dòng {e.Index + 2}")
    return photos, clips, events


def original_line_settings(geometry):
    """Retain published pre-CAM07 benchmark settings without changing the live config."""
    counting = dict(geometry["line_counting"])
    counting.pop("endpoint_consensus_lines", None)
    counting.pop("opposing_motion_lines", None)
    return {**geometry, "line_counting": counting}


def load_geometry(snapshot, config):
    geo = yaml.safe_load(snapshot.read_text(encoding="utf-8"))
    if config is not None:
        current = yaml.safe_load(config.read_text(encoding="utf-8"))
        for key in ("site_id", "session_id", "lines", "zones"):
            if current[key] != geo[key]:
                raise ValueError(f"{key} khác bộ nhãn, không thể so sánh")
        if current["line_counting"]["margin_ratio"] != geo["line_counting"]["margin_ratio"]:
            raise ValueError("Không được thay đổi đoạn đo của bộ nhãn")
        geo["line_counting"] = current["line_counting"]
    return geo


def predict(folder, geo, cam, photos, clips, *, full_session=False):
    meta = json.loads((folder / "run_metadata.json").read_text(encoding="utf-8"))
    if (meta["info"]["source_fps"] != 10 or meta["stats"]["camera"] != cam
            or set(photos.source) | set(clips.source) != {meta["source"]}
            or meta["frames"] <= max(photos.frame_id.max(), clips.last_frame.max())):
        raise ValueError(f"{cam} sai nguồn hoặc thiếu frame")
    zones = [z for z in load_zones_from_dict(geo) if z.camera_id == cam]
    lines = [l for l in load_lines_from_dict(geo) if l.camera_id == cam]
    if (set(photos.zone_id) | set(clips.zone_id) != {z.zone_id for z in zones}
            or any(set(clips[k + "_id"]) != {l.line_id for l in lines if l.line_type == k}
                   for k in DIRECTIONS)):
        raise ValueError(f"{cam} sai vùng hoặc vạch")
    columns = {
        "camera_id", "frame_id", "track_id", "bottom_center_x", "bottom_center_y",
        "frame_width", "frame_height", "timestamp", "bbox_y1",
    }
    tracks = pd.read_csv(folder / "tracking_results.csv", usecols=columns.__contains__)
    if (len(tracks) != meta["stats"]["detections"] or not tracks.camera_id.eq(cam).all()
            or not tracks.frame_width.eq(960).all() or not tracks.frame_height.eq(540).all()):
        raise ValueError(f"{cam} thiếu dữ liệu hoặc sai hệ tọa độ")
    frames = tracks[tracks.frame_id.isin(photos.frame_id)]
    assigned = assign_zones(frames, zones)
    counts = (assigned.groupby(["frame_id", "zone_id"]).track_id.nunique().to_dict()
              if not assigned.empty else {})
    if full_session:
        if meta["frames"] != meta["info"]["total_frames"]:
            raise ValueError(f"{cam} chưa xử lý hết video")
    else:
        # Retain full history and confirmation frames for every track touching a clip.
        mask = pd.Series(False, index=tracks.index)
        for c in clips.itertuples():
            mask |= tracks.frame_id.between(c.frame_id, c.last_frame)
        tracks = tracks[tracks.track_id.isin(tracks.loc[mask, "track_id"])]
    cfg = LineCountingConfig(fps=10, **geo["line_counting"])
    events = count_crossings(tracks, lines, geo["site_id"], geo["session_id"], cfg)
    return counts, events


def compare_clip(c, labels, events, tolerance):
    observed = [e for e in events if c.frame_id <= e.frame_id <= c.last_frame
                and e.camera_id == c.camera_id]
    for kind, directions in DIRECTIONS.items():
        line = getattr(c, kind + "_id")
        for direction in directions:
            gt = [e.frame_id for e in labels if e.line_id == line and e.direction == direction]
            pred = [e.frame_id for e in observed if e.line_id == line and e.direction == direction]
            for result, a, b in match_frames(gt, pred, tolerance):
                yield dict(file=c.file, camera_id=c.camera_id, split=c.split, line_type=kind,
                           line_id=line, direction=direction, result=result, gt_frame=a, pred_frame=b)


def summarize(photos, clips, matches):
    occupancy, crossing = [], []
    for split, group in photos.groupby("split"):
        for cam in ["ALL", *sorted(group.camera_id.unique())]:
            p = group if cam == "ALL" else group[group.camera_id == cam]
            subset = clips[clips.split == split]
            if cam != "ALL":
                subset = subset[subset.camera_id == cam]
            error = p.predicted - p.ground_truth_occupancy
            occupancy.append(dict(split=split, camera_id=cam, images=len(p),
                                  MAE=error.abs().mean(), RMSE=(error ** 2).mean() ** 0.5))
            rows = matches[matches.file.isin(subset.file)]
            for kind in ["ALL", *DIRECTIONS]:
                selected = rows if kind == "ALL" else rows[rows.line_type == kind]
                tp, fp, fn = (int(selected.result.eq(k).sum()) for k in ("TP", "FP", "FN"))
                crossing.append(dict(
                    split=split, camera_id=cam, line_type=kind, clips=len(subset),
                    TP=tp, FP=fp, FN=fn, precision=tp / (tp + fp) if tp + fp else None,
                    recall=tp / (tp + fn) if tp + fn else None,
                    F1=2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
                ))
    return pd.DataFrame(occupancy), pd.DataFrame(crossing)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gt", type=Path, default=Path("data/own_data/plaza_01/session_001/annotations/gt_v1"))
    parser.add_argument("--run", type=Path, default=Path("artifacts/runs/full_35m_7cam"))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--final-photos", action="store_true",
                        help="Dùng gt_v1/final/zone_occupancy_gt.csv, giữ nguyên nhãn clip")
    parser.add_argument("--geometry", type=Path, default=Path("configs/geometry.yaml"))
    parser.add_argument("--baseline", action="store_true", help="Dùng tham số gốc của bộ nhãn")
    parser.add_argument("--full-session", action="store_true", help="Xuất lượt qua vạch cả phiên")
    parser.add_argument("--split-tick", type=int, default=10000)
    parser.add_argument("--tolerance-frames", type=int, default=5)
    args = parser.parse_args()
    if args.out is None:
        args.out = Path("artifacts/runs/gd1_10") / ("photos_final/eval" if args.final_photos else "current")
    photos, clips, labels = read_labels(args.gt, args.split_tick, final_photos=args.final_photos)
    geo = load_geometry(args.gt / "geometry.yaml", None if args.baseline else args.geometry)
    rows = []
    full_rows = []
    for cam, group in photos.groupby("camera_id"):
        videos = clips[clips.camera_id == cam]
        counts, events = predict(args.run / cam, geo, cam, group, videos,
                                 full_session=args.full_session)
        if args.full_session:
            full_rows.extend(asdict(e) for e in events)
        photos.loc[group.index, "predicted"] = [
            counts.get((p.frame_id, p.zone_id), 0) for p in group.itertuples()]
        for c in videos.itertuples():
            gt = list(labels[labels.file == c.file].itertuples())
            rows.extend(compare_clip(c, gt, events, args.tolerance_frames))
    photos["predicted"] = photos.predicted.astype(int)
    photos["error"] = photos.predicted - photos.ground_truth_occupancy
    matches = pd.DataFrame(rows, columns=["file", "camera_id", "split", "line_type", "line_id",
                                          "direction", "result", "gt_frame", "pred_frame"])
    for key in ("TP", "FP", "FN"):
        totals = matches[matches.result == key].file.value_counts()
        clips[key] = clips.file.map(totals).fillna(0).astype(int)
    occ, cross = summarize(photos, clips, matches)
    args.out.mkdir(parents=True, exist_ok=True)
    if args.full_session:
        full = pd.DataFrame(full_rows, columns=[f.name for f in fields(CrossingEvent)])
        full.to_csv(args.out / "session_events.csv", index=False, encoding="utf-8-sig")
        totals = pd.crosstab(full.camera_id, full.direction).reindex(
            index=sorted(photos.camera_id.unique()), columns=["IN", "OUT", "FORWARD", "REVERSE"],
            fill_value=0)
        totals.to_csv(args.out / "session_counts.csv", encoding="utf-8-sig")
    for name, table in [("photos", photos), ("clips", clips), ("matches", matches),
                        ("occupancy", occ), ("crossing", cross)]:
        table.to_csv(args.out / f"{name}.csv", index=False, encoding="utf-8-sig", float_format="%.6g")
    status = ("Ảnh đã chốt trong final/zone_occupancy_gt.csv sau đối chiếu có AI hỗ trợ. "
              "Lượt qua vạch vẫn dùng nhãn sơ bộ, chờ người kiểm tra độc lập."
              if args.final_photos else WARNING)
    report = (f"{status}\nNguồn {args.run} | Nhãn {args.gt}\n"
              f"Tham số {geo['line_counting']} | Cả phiên {args.full_session}\n"
              f"Test từ tick {args.split_tick} | Dung sai ±{args.tolerance_frames} frame\n\n"
              + occ[occ.camera_id == "ALL"].to_string(index=False) + "\n\n"
              + cross[cross.camera_id == "ALL"].to_string(index=False) + "\n")
    (args.out / "report.txt").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
