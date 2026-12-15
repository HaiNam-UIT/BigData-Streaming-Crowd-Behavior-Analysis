"""Replay the seven full histories against frozen GD4.4 results, without overwriting them."""
import json
from shutil import copyfile

import pandas as pd

from ai_service.config import load_yaml
from ai_service.preprocessing import ReplayTimeline
from evaluation.benchmark_plaza_models import GT
from evaluation.evaluate_plaza import load_geometry
from evaluation.plaza_crossings import crossings, session_tracks
from evaluation.verify_full_v7 import BASE, MODEL, OUT, RUNS, SOURCE, gd1, quality, validate_series
from spatial.plaza import CAMERAS, ROOT
from spatial.timeseries import layout, windows

DEST = RUNS / "cam07_review"
KEYS = ["camera_id", "line_id", "track_id", "tick", "frame_id", "direction"]


def compare(previous, current):
    changed = previous.merge(current, on=KEYS, how="outer", indicator=True, validate="one_to_one")
    changed = changed[changed._merge != "both"].copy()
    if not changed.camera_id.eq("CAM07").all():
        raise ValueError("Unexpected change on another camera")
    changed["action"] = changed.pop("_merge").map({"left_only": "removed", "right_only": "added"})
    return changed.sort_values(["tick", "line_id"])


def metrics(folder, projections, clocks, destination):
    result = gd1(folder, projections, clocks, destination)
    photos = pd.read_csv(destination / "photos.csv")
    matches = pd.read_csv(destination / "matches.csv")
    cam = matches[matches.camera_id == "CAM07"]
    ph = photos[photos.camera_id == "CAM07"]
    result["cam07_test"] = quality(ph[ph.split == "test"], cam[cam.split == "test"])
    result["by_line"] = {}
    for kind, rows in cam.groupby("line_type"):
        tp, fp, fn = (int(rows.result.eq(key).sum()) for key in ("TP", "FP", "FN"))
        result["by_line"][kind] = dict(tp=tp, fp=fp, fn=fn, f1=round(2*tp/(2*tp+fp+fn), 5))
    return result


def check(name, detector, baseline, tracks, projections, geometry, clocks, mapping):
    out = DEST / name
    series = out / "series"
    series.mkdir(exist_ok=True, parents=True)
    old = pd.read_parquet(baseline / "crossings.parquet")
    published = "gd4-4-v7.json" if name == "v7" else "gd4-4.json"
    expected = json.loads((ROOT / "docs" / published).read_bytes())["session"]
    if len(old) != expected["crossings"] or any(
            old[old.camera_id == cam].groupby("direction").size().to_dict() != row["directions"]
            for cam, row in expected["per_camera"].items()):
        raise ValueError(f"Unexpected GD4.4 baseline for {name}")
    ticks = pd.read_parquet(baseline / "ticks.parquet")
    meta = json.loads((projections / "report.json").read_bytes())
    inputs = session_tracks(tracks, clocks, geometry, meta, detector=detector)
    events = crossings(inputs, geometry, clocks, geometry["session_id"])
    changes = compare(old, events)
    changes.to_csv(out / "changes.csv", index=False)
    events.to_parquet(series / "crossings.parquet", index=False)
    for filename in ("ticks.parquet", "points.parquet"):
        copyfile(baseline / filename, series / filename)
    zones, lines, routes = windows(ticks, events, clocks, *mapping)
    for key, df in (("zones", zones), ("lines", lines), ("routes", routes)):
        df.to_csv(series / f"{key}_10s.csv", index=False)
    pd.testing.assert_frame_equal(pd.read_csv(series / "zones_10s.csv"),
                                  pd.read_csv(baseline / "zones_10s.csv"))
    check_series = validate_series(series, baseline)
    results = {}
    for stage, folder, table in (("before", baseline, old), ("after", series, events)):
        scores = metrics(folder, projections, clocks, out / stage)
        scores["session"] = dict(total=len(table), cameras=table.groupby("camera_id").size().to_dict(),
                                 cam07=table[table.camera_id == "CAM07"].groupby("direction").size().to_dict())
        results[stage] = scores
        print(name, stage, scores["session"], scores["per_camera"]["CAM07"], flush=True)
    for cam in CAMERAS:
        if cam != "CAM07" and results["before"]["per_camera"][cam] != results["after"]["per_camera"][cam]:
            raise ValueError(f"Unexpected label comparison for {cam}")
    if check_series["repeat_within_1s"]:
        raise ValueError("Repeated crossing on the same line and track")
    results["changes"] = changes.to_dict("records")
    results["repeat_within_1s"] = check_series["repeat_within_1s"]
    return results


def main():
    config = load_yaml(SOURCE)
    geometry = load_geometry(GT / "geometry.yaml", ROOT / "configs/geometry.yaml")
    clocks = {cam: ReplayTimeline.from_config(config["timeline"], cam) for cam in CAMERAS}
    mapping = layout(geometry, load_yaml(ROOT / "configs/verified_routes.yaml"))
    results = dict(line_counting=geometry["line_counting"])
    for name, detector, baseline, tracks, projections in (
            ("v7", MODEL.stem, OUT / "series", OUT / "tracks", OUT / "projections"),
            ("yolo11n", "yolo11n", BASE, RUNS / "full_35m_7cam", RUNS / "gd42")):
        results[name] = check(name, detector, baseline, tracks, projections, geometry, clocks, mapping)
    (DEST / "report.json").write_text(json.dumps(results, indent=2, allow_nan=False)+"\n", encoding="utf8")


if __name__ == "__main__":
    main()
