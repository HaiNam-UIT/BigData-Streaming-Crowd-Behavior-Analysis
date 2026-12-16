"""Read-only model of the aligned Plaza V7 replay for GD6.1."""
import json
from types import SimpleNamespace

import cv2
import numpy as np
import pandas as pd
import yaml

from dashboard.frames import targets
from spatial.ownership import Ownership
from spatial.plaza import Camera, CAMERAS, ROOT, load_config

RUNS = ROOT / "artifacts/runs"
KEY = ["camera_id", "start_tick"]


def geometry(runs=None):
    if runs is None:
        from spatial.overlap import PlazaMap
        world = PlazaMap()
    else:
        with np.load(runs / "gd44_v7/projections/masks.npz") as m:
            world = SimpleNamespace(step=m["step_m"].item(), zones=m["zones"])
    order = json.loads((ROOT / "docs/gd4-3-residual.json").read_bytes())["priority"]
    owner = Ownership(world, order)
    config = load_config()
    lines = yaml.safe_load((ROOT / "configs/geometry.yaml").read_text(encoding="utf8"))["lines"]
    result = []
    for i, name in enumerate(CAMERAS, 1):
        mask = (owner.grid == i).astype("uint8")
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        anchor = cv2.minMaxLoc(cv2.distanceTransform(mask, cv2.DIST_L1, 3))[3]
        paths = [cv2.approxPolyDP(c, 1.25, True).reshape(-1, 2).tolist() for c in contours if len(c) >= 3]
        camera = Camera(config["cameras"][name])
        x, y, _ = camera.center
        direction = np.arctan2(camera.R[2, 0], camera.R[2, 1])
        result.append(dict(name=name, paths=paths, anchor=anchor,
                           lines=[line for line in lines if line["camera_id"] == name],
                           area=round(float(mask.sum()) * world.step**2, 4),
                           pin=[round((y+9)/world.step, 2), round((x+3)/world.step, 2)],
                           angle=round(float(np.degrees(direction)), 2)))
    return result


def assemble(zones, lines, scores, quality):
    expected = pd.MultiIndex.from_product([CAMERAS, range(0, 21000, 100)], names=KEY)
    for frame in (zones, lines, scores, quality):
        if not frame.set_index(KEY).index.sort_values().equals(expected):
            raise ValueError("Cần đủ 210 cửa sổ duy nhất cho từng camera")
    for frame in (zones, lines):
        if not (frame.site_id.eq("PLAZA_01") & frame.session_id.eq("session_001")
                & frame.stop_tick.eq(frame.start_tick + 100)).all():
            raise ValueError("Sai phiên hoặc thời gian")
    df = zones.merge(lines[KEY + ["complete", "IN", "OUT", "FORWARD", "REVERSE", "flow_confirmed_1m"]],
                     on=KEY + ["complete"], validate="1:1")
    df = df.merge(scores[KEY + ["zone_id", "flag", "score", "ai_start", "ready_tick", "active"]],
                  on=KEY + ["zone_id"], validate="1:1")
    df = df.merge(quality[KEY + ["zone_id", "baseline_active", "display_active", "status"]],
                  on=KEY + ["zone_id"], validate="1:1")
    if (len(df) != len(expected) or not df.active.fillna("").eq(df.baseline_active.fillna("")).all()
            or not df.complete.eq(df.status.ne("NO_DATA")).all()):
        raise ValueError("Các đầu vào GD5 không khớp")
    df = df.sort_values(KEY).reset_index(drop=True)
    df["flow"] = df.FORWARD + df.REVERSE
    # GD5.1 deliberately stops the rolling context at gaps and split boundaries.
    fields = ["occupancy", "density_m2", "IN", "OUT", "FORWARD", "REVERSE", "flow", "mean_1m", "flow_confirmed_1m"]
    df.loc[~df.complete, fields] = np.nan
    if df.loc[df.complete, fields[:-2]].isna().any().any():
        raise ValueError("Thiếu chỉ số trong cửa sổ hợp lệ")
    return df


def build(runs=RUNS):
    sources = yaml.safe_load((ROOT / "producer/video_sources.yaml").read_text(encoding="utf8"))
    timeline = sources["timeline"]
    df = assemble(*(pd.read_csv(runs / f) for f in (
        "gd51/zones_10s.csv", "gd51/lines_10s.csv", "gd54/comparison.csv", "count_uncertain/windows.csv")))
    series = runs / "cam07_review/v7/series"
    ticks = pd.read_parquet(series / "ticks.parquet", columns=["tick", "missing_cameras", "complete"])
    np.testing.assert_array_equal(ticks.tick, np.arange(timeline["ticks"]))
    missing = ticks[~ticks.complete]
    if not missing.missing_cameras.str.len().gt(0).all():
        raise ValueError("Thiếu tên camera tại tick mất dữ liệu")
    points = pd.read_parquet(series / "points.parquet", columns=["tick", "x_m", "y_m"])
    snapshots = {}
    for t, pts in points[points.tick.isin(df.stop_tick - 1)].groupby("tick"):
        snapshots[int(t)] = np.round((pts[["y_m", "x_m"]].to_numpy()+[9, 3])*20, 1).tolist()
    cameras = geometry(runs)
    for cam in cameras:
        local = df[df.camera_id.eq(cam["name"])].copy()
        if local.zone_id.nunique() != 1 or not np.allclose(local.area_m2, cam["area"]):
            raise ValueError(f"Kiểm tra mặt bằng {cam['name']}")
        cam["zone"] = local.zone_id.iloc[0]
        frames = {tick: f for f, tick in targets(timeline, cam["name"]).items()}
        local["last"] = local.stop_tick.clip(upper=len(ticks))-1
        local["frame"] = local["last"].map(frames)
        gaps = missing[missing.missing_cameras.str.contains(cam["name"])].tick.floordiv(100).value_counts()
        local["source_ticks"] = local["last"] + 1 - local.start_tick - local.start_tick.floordiv(100).map(gaps).fillna(0)
        fields = ["start_tick", "last", "source_ticks", "frame", "valid_ticks", "occupancy", "density_m2",
                  "flow", "IN", "OUT", "FORWARD", "REVERSE", "mean_1m", "flow_confirmed_1m",
                  "flag", "score", "display_active", "status", "ready_tick", "ai_start"]
        cam["rows"] = json.loads(local[fields].to_json(orient="records", double_precision=7))
    alerts = pd.read_csv(runs / "gd53_fixed/alerts.csv")
    events = [dict(cam=r.camera_id, tick=int(r.window_end_tick), emitted=int(r.emitted_tick),
                   kind=r.alert_type, value=r.value, threshold=r.threshold) for r in alerts.itertuples()]
    threshold = json.loads((runs / "gd54/model.json").read_bytes())["threshold"]
    for r in df[df.ai_start].itertuples():
        events.append(dict(cam=r.camera_id, tick=r.start_tick+100, emitted=r.ready_tick,
                           kind="FOREST", value=r.score, threshold=threshold))
    for line in (runs / "count_uncertain/alerts.jsonl").read_text(encoding="utf8").splitlines():
        e = json.loads(line)["evidence"]
        events.append(dict(cam=e["camera_id"], tick=e["emitted_tick"], emitted=e["emitted_tick"],
                           kind="COUNT_UNCERTAIN", value=e["value"], threshold=e["threshold"]))
    return dict(cameras=cameras, points=snapshots, events=sorted(events, key=lambda e: -e["tick"]),
                threshold=threshold, ticks=len(ticks))
