"""Compare full-history GD4.4 outputs on synchronized frames and the original GD1 labels."""
from collections import Counter
import json

import numpy as np
import pandas as pd

from ai_service.config import load_yaml
from ai_service.preprocessing import ReplayTimeline
from evaluation.benchmark_gd1_v7 import digest
from evaluation.benchmark_plaza_models import GT
from evaluation.check_ownership import reference, score
from evaluation.check_recovery import replay, session, subset_counts
from evaluation.evaluate_plaza import compare_clip, load_geometry, original_line_settings, read_labels
from evaluation.export_timeseries import RUNS, export
from evaluation.full_v7 import CAMERAS, MODEL, OUT, ROOT, SOURCE, video_info
from evaluation.plaza_crossings import session_tracks
from evaluation.project_plaza import frame_lookup
from evaluation.project_plaza import run as project
from spatial.overlap import PlazaMap
from spatial.ownership import Ownership
from spatial.recovery import LAG, OverlapRecovery
from spatial.timeseries import layout

BASE = RUNS / "gd44/gd42"


def compare_cache(current, previous):
    """Compare the original GD1 batch subset before ByteTrack changes its history."""
    with np.load(current) as full, np.load(previous) as sample:
        indices = sample["indices"]
        sizes, boxes = full["sizes"], full["boxes"]
        if (not np.all(np.diff(indices) > 0) or indices[0] < 0 or indices[-1] >= len(sizes)
                or not np.array_equal(full["indices"], np.arange(len(sizes)))):
            raise ValueError("Unexpected benchmark indices")
        mask = np.repeat(np.isin(full["indices"], indices), sizes)
        return dict(samples=len(indices), boxes=int(mask.sum()),
                    changed_counts=int((sizes[indices] != sample["sizes"]).sum()),
                    exact=np.array_equal(boxes[mask], sample["boxes"]))


def quality(photos, matches):
    error = photos.predicted - photos.ground_truth_occupancy
    tp, fp, fn = [int(matches.result.eq(key).sum()) for key in ("TP", "FP", "FN")]
    return dict(images=len(photos), mae=round(float(error.abs().mean()), 5),
                rmse=round(float(np.sqrt((error**2).mean())), 5), tp=tp, fp=fp, fn=fn,
                precision=round(tp/(tp+fp), 5) if tp+fp else None,
                recall=round(tp/(tp+fn), 5) if tp+fn else None,
                f1=round(2*tp/(2*tp+fp+fn), 5) if tp+fp+fn else None)


def compare_history(photos, matches, old_photos, old_matches, destination):
    """Keep multiplicity when several people cross the same line on one frame."""
    keys = ["camera_id", "tick", "frame_id", "split", "ground_truth_occupancy"]
    paired = photos[keys + ["predicted"]].merge(old_photos[keys + ["predicted"]], on=keys,
                                                 suffixes=("_full", "_short"), validate="one_to_one")
    if len(paired) != len(photos) or len(paired) != len(old_photos):
        raise ValueError("Different GD1 samples")
    changed = paired[paired.predicted_full != paired.predicted_short]
    changed.to_csv(destination / "changed_photos.csv", index=False)
    columns = ["camera_id", "line_id", "direction", "split", "result", "gt_frame", "pred_frame"]

    def multiset(df):
        return Counter(df[columns].fillna(-1).itertuples(index=False, name=None))

    full, short = multiset(matches), multiset(old_matches)
    changes = [(side, *item) for side, diff in (("full", full-short), ("short", short-full))
               for item in sorted(diff.elements())]
    pd.DataFrame(changes, columns=["history", *columns]).replace(-1, np.nan).to_csv(
        destination / "changed_matches.csv", index=False)
    return dict(changed_photos=len(changed), only_full=sum((full-short).values()),
                only_short=sum((short-full).values()))


def gd1(folder, projections, clocks, destination):
    photos, clips, labels = read_labels(GT, 10000, final_photos=True)
    if (len(labels), len(photos), len(clips)) != (621, 210, 21):
        raise ValueError("Unexpected original GD1 sample")
    events = list(pd.read_parquet(folder / "crossings.parquet").itertuples())
    rows = []
    for cam in CAMERAS:
        clock = clocks[cam]
        selected = photos[photos.camera_id == cam]
        video = clips[clips.camera_id == cam]
        if (any(clock.source_frame(p.tick) != p.frame_id for p in selected.itertuples())
                or any(clock.source_frame(c.tick + i) != c.frame_id + i
                       for c in video.itertuples() for i in range(600))):
            raise ValueError(f"GD1 source frame mismatch for {cam}")
        # GD1 counts the original camera polygon, including points outside the common floor grid.
        frame = pd.read_parquet(projections / f"{cam}.parquet", columns=["frame_id", "zone_id", "track_id"],
                                filters=[("frame_id", "in", selected.frame_id.tolist())])
        counts = frame.groupby(["frame_id", "zone_id"]).track_id.nunique()
        photos.loc[selected.index, "predicted"] = [
            counts.get((p.frame_id, p.zone_id), 0) for p in selected.itertuples()]
        for clip in video.itertuples():
            gt = list(labels[labels.file == clip.file].itertuples())
            rows.extend(compare_clip(clip, gt, events, 5))
    photos["predicted"] = photos.predicted.astype(int)
    matches = pd.DataFrame(rows)
    if matches.result.isin(["TP", "FN"]).sum() != len(labels):
        raise ValueError("Lost reference crossings")
    destination.mkdir(parents=True, exist_ok=True)
    photos[["camera_id", "frame_id", "tick", "split", "ground_truth_occupancy", "predicted"]].to_csv(
        destination / "photos.csv", index=False)
    matches.to_csv(destination / "matches.csv", index=False)
    test = quality(photos[photos.split == "test"], matches[matches.split == "test"])
    return dict(all=quality(photos, matches), test=test,
                per_camera={c: quality(photos[photos.camera_id == c], matches[matches.camera_id == c])
                            for c in CAMERAS})


def wildtrack(folder, world, owner, zones):
    points = pd.read_parquet(folder / "points.parquet", filters=[("tick", ">=", 1000), ("tick", "<", 2000)])
    ticks = pd.read_parquet(folder / "ticks.parquet").set_index("tick")
    samples, errors = [], []
    for t in range(1000, 2000, 5):
        truth, seen = reference(world, RUNS / "gd41/annotations_positions", t)
        ref = truth[np.logical_or.reduce(list(seen.values()))]
        estimates = points[points.tick == t]
        groups = {c: estimates.loc[estimates.source_camera == c, ["x_m", "y_m"]].to_numpy()
                  for c in CAMERAS}
        samples.append((truth, seen, groups))
        counts = np.bincount(owner.lookup(ref), minlength=len(CAMERAS)+1)
        if len(estimates) != ticks.at[t, "total"]:
            raise ValueError(f"Wrong fused count at {t}")
        errors.append([ticks.at[t, zones[c]] - counts[i] for i, c in enumerate(CAMERAS, 1)])
    return dict(plaza=score(samples, radius=.5), overlap=subset_counts(samples, .5),
                zone_mae=dict(zip([zones[c] for c in CAMERAS], np.abs(errors).mean(axis=0).tolist())))


def validate_series(folder, baseline):
    ticks = pd.read_parquet(folder / "ticks.parquet")
    previous = pd.read_parquet(baseline / "ticks.parquet")
    pd.testing.assert_frame_equal(ticks[["tick", "complete", "missing_cameras", "timestamp"]],
                                  previous[["tick", "complete", "missing_cameras", "timestamp"]])
    zones = pd.read_csv(folder / "zones_10s.csv")
    lines = pd.read_csv(folder / "lines_10s.csv")
    events = pd.read_parquet(folder / "crossings.parquet")
    for frame, keys, field in ((zones, ["zone_id"], "occupancy"),
                               (lines, ["camera_id", "line_id", "direction"], "crossings")):
        if (frame.duplicated(["start_tick", *keys]).any() or
                not frame.complete.eq(frame[field].notna()).all() or
                not frame.complete.eq(frame.valid_ticks == 100).all()):
            raise ValueError("Invalid window completeness or repeated window")
    if (len(zones) != 1470 or len(lines) != 5880 or zones.complete.sum() != 1456
            or lines.complete.sum() != 5848 or not events.frame_id.notna().all()
            or lines.observed_crossings.sum() != len(events)
            or zones.person_ticks.sum() + ticks.unassigned.sum() != ticks.total.sum()):
        raise ValueError("Incomplete synchronized export")
    valid = ticks.complete
    delta = (ticks.loc[valid, "total"] - previous.loc[valid, "total"]).astype(int)
    gap = events.sort_values("tick").groupby(["camera_id", "line_id", "track_id"]).tick.diff()
    return dict(mean=round(float(ticks.total.mean()), 5), peak=int(ticks.total.max()),
                peak_tick=int(ticks.loc[ticks.total.idxmax(), "tick"]),
                higher=int((delta > 0).sum()), lower=int((delta < 0).sum()), equal=int((delta == 0).sum()),
                repeat_within_1s=int((gap <= 10).sum()))


def check_empty_frames(cam, clock, projection, detections, meta):
    """Distinguish absent source frames, observed empties and unconfirmed tracks."""
    with np.load(detections) as data:
        sizes = data["sizes"]
    lookup, missing = frame_lookup(clock, len(sizes))
    aligned = lookup >= 0
    seen = pd.read_parquet(projection, columns=["tick"]).tick.unique()
    empty = np.setdiff1d(lookup[aligned], seen)
    no_detection = lookup[aligned & (sizes == 0)]
    if (not np.isin(no_detection, empty).all() or missing != meta["missing_ticks"]
            or len(empty) != meta["empty_ticks"] or len(seen)+len(empty)+len(missing) != clock.ticks):
        raise ValueError(f"Unexpected empty frame counts on {cam}")
    return dict(missing=missing, empty_tracks=len(empty), no_detections=len(no_detection),
                detections_without_track=len(empty)-len(no_detection), in_polygon=meta["in_zone"],
                on_grid_in_polygon=meta["zone_on_grid"])


def main():
    cfg = load_yaml(SOURCE)
    manifest = json.loads((OUT / "detections/manifest.json").read_bytes())
    frozen = json.loads((ROOT / "docs/gd4-3-residual.json").read_bytes())
    if (manifest["videos"] != video_info() or manifest["sha256"] != digest(MODEL)
            or manifest["sha256"] != frozen["sha256"] or frozen["lag_ticks"] != LAG):
        raise ValueError("Video, weights or fusion lag mismatch")
    # The historical V7 series is the before-side of evaluation.review_cam07.
    geometry = original_line_settings(load_geometry(GT / "geometry.yaml", ROOT / "configs/geometry.yaml"))
    mapping = layout(geometry, load_yaml(ROOT / "configs/verified_routes.yaml"))
    world = PlazaMap()
    clocks = {c: ReplayTimeline.from_config(cfg["timeline"], c) for c in CAMERAS}
    owner = Ownership(world, frozen["priority"])
    recovery = OverlapRecovery(**frozen["config"])
    details = {}
    sample = RUNS / "plaza_gd1_v7/yolo26n_v7"
    sample_info = json.loads((sample / "model.json").read_bytes())
    if any(sample_info[k] != manifest[k] for k in ("sha256", "options", "ultralytics", "torch")):
        raise ValueError("Different GD1 inference settings")
    for cam in CAMERAS:
        path = OUT / "tracks" / cam
        cache = json.loads((OUT / f"detections/{cam}.json").read_bytes())
        tracks = json.loads((path / "run_metadata.json").read_bytes())
        if (tracks["model_sha256"] != manifest["sha256"] or tracks["source_sha256"] != digest(SOURCE)
                or tracks["tracks_sha256"] != digest(path / "tracking_results.csv")
                or tracks["cache_sha256"] != cache["sha256"] or tracks["frames"] != cache["frames"]
                or digest(OUT / f"detections/{cam}.npz") != cache["sha256"]
                or tracks["frames"] != manifest["videos"][cam]["frames"]):
            raise ValueError(f"Unexpected tracks for {cam}")
        details[cam] = dict(frames=cache["frames"], detections=cache["detections"],
                            tracked=tracks["stats"]["detections"], seconds=cache["seconds"],
                            tracking_seconds=tracks["tracking_seconds"],
                            gd1=compare_cache(OUT / f"detections/{cam}.npz", sample / f"{cam}.npz"))
    project(OUT / "tracks", OUT / "projections")
    meta = json.loads((OUT / "projections/report.json").read_bytes())
    for cam in CAMERAS:
        details[cam]["aligned"] = check_empty_frames(
            cam, clocks[cam], OUT / f"projections/{cam}.parquet", OUT / f"detections/{cam}.npz",
            meta["cameras"][cam])
    print("GD4.3 replay", flush=True)
    previous = OUT / "recovery.parquet"
    audit = replay(session(world, OUT / "projections"), owner, recovery, previous)
    print(audit, flush=True)
    tracks = session_tracks(OUT / "tracks", clocks, geometry, meta, detector=MODEL.stem)
    folder = OUT / "series"
    summary = export(folder, session(world, OUT / "projections"), tracks, range(meta["ticks"]),
                     previous, owner, recovery, clocks, geometry, mapping, world.session)
    baseline = json.loads((ROOT / "docs/gd4-4.json").read_bytes())["session"]
    if (pd.read_parquet(BASE / "ticks.parquet").total.sum() != baseline["total"]
            or len(pd.read_parquet(BASE / "crossings.parquet")) != baseline["crossings"]):
        raise ValueError("Baseline differs from GD4.4")
    report = dict(model=MODEL.name, sha256=manifest["sha256"], gpu=manifest["gpu"],
                  options=manifest["options"], batch=manifest["batch"],
                  source_frames=sum(d["frames"] for d in details.values()),
                  detector_seconds=round(sum(d["seconds"] for d in details.values()), 3),
                  inputs=details, session=summary, audit=audit, comparison=validate_series(folder, BASE),
                  gd1={}, wildtrack={})
    for model, path, projections in (("yolo11n", BASE, RUNS / "gd42"),
                                     ("v7", folder, OUT / "projections")):
        report["gd1"][model] = gd1(path, projections, clocks, OUT / "gd1" / model)
        report["wildtrack"][model] = wildtrack(path, world, owner, mapping[0])
        print(model, report["gd1"][model]["test"], report["wildtrack"][model]["plaza"], flush=True)
    full = OUT / "gd1/v7"
    report["history"] = compare_history(
        pd.read_csv(full / "photos.csv"), pd.read_csv(full / "matches.csv"),
        pd.read_csv(sample / "photos.csv"),
        pd.read_csv(RUNS / "plaza_occlusion/yolo26n_v7/original_after.csv"), full)
    (OUT / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
