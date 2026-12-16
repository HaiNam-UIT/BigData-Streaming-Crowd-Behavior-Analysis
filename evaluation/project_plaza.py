"""Replay stored GD1 tracks onto the common Plaza timeline and audit GD4.2 projections."""

import argparse
from itertools import combinations
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from ai_service.preprocessing import ReplayTimeline
from spatial.overlap import PlazaMap, areas
from spatial.plaza import ROOT, CAMERAS

RUNS = ROOT / "artifacts/runs"
FIELDS = ["site_id", "session_id", "camera_id", "frame_id", "track_id", "bottom_center_x",
          "bottom_center_y", "frame_width", "frame_height", "bbox_x1", "bbox_x2", "bbox_y2"]


def frame_lookup(clock, frames):
    inverse = np.full(frames, -1, dtype=int)
    missing = []
    for tick in range(clock.ticks):
        frame = clock.source_frame(tick)
        if frame is None:
            missing.append(tick)
        elif frame >= frames or inverse[frame] != -1:
            raise ValueError("Inconsistent source timeline")
        else:
            inverse[frame] = tick
    return inverse, missing


def project_csv(world, name, source, clock, directory, out):
    meta = json.loads((directory / "run_metadata.json").read_text(encoding="utf8"))
    frames = meta["frames"]
    df = pd.read_csv(directory / "tracking_results.csv", usecols=FIELDS)
    if (meta["source"] != source["file"] or meta["info"]["source_fps"] != clock.fps
            or frames != meta["info"]["total_frames"] or len(df) != meta["stats"]["detections"]
            or df.frame_id.nunique() + meta["stats"]["empty_frames"] != frames
            or not df.frame_id.between(0, frames-1).all() or not df.frame_id.is_monotonic_increasing
            or df.duplicated(["frame_id", "track_id"]).any() or df.isna().any().any()
            or not pd.api.types.is_integer_dtype(df.track_id) or not pd.api.types.is_integer_dtype(df.frame_id)
            or not (df.site_id.eq(world.site) & df.session_id.eq(world.session) & df.camera_id.eq(name)
                    & df.frame_width.eq(960) & df.frame_height.eq(540)).all()
            or not np.allclose(df.bottom_center_x, (df.bbox_x1 + df.bbox_x2)/2)
            or not np.allclose(df.bottom_center_y, df.bbox_y2)):
        raise ValueError(f"Unexpected tracking inputs on {name}")
    lookup, missing = frame_lookup(clock, frames)
    df["tick"] = lookup[df.frame_id.to_numpy()]
    rows = len(df)
    df = df.loc[df.tick >= 0, [*FIELDS[:7], "tick"]].copy()
    df["timestamp"] = clock.epoch + pd.to_timedelta(df.tick / clock.fps, unit="s")
    uv = df[["bottom_center_x", "bottom_center_y"]].to_numpy()
    xy, valid, own, peers = world.project(name, uv)
    finite = np.isfinite(xy).all(axis=1)
    status = np.select([valid, finite, uv[:, 1] >= 540], ["on_grid", "off_grid", "bottom_cut"], "invalid")
    df["projection"] = status
    df["zone_id"] = np.where(own, source["zone_id"], None)
    df["zone_peer_mask"] = peers
    df["x_m"], df["y_m"] = np.where(valid[:, None], xy, np.nan).T
    if not (np.isfinite(uv).all() and np.all(uv >= 0) and (uv <= [960, 540]).all()):
        raise ValueError("Invalid image coordinates")
    path = out / f"{name}.parquet"
    df.to_parquet(path, engine="pyarrow", index=False)
    saved = pd.read_parquet(path)
    pd.testing.assert_frame_equal(df.reset_index(drop=True), saved, check_dtype=False, check_exact=True)
    present = np.bincount(df.tick, minlength=clock.ticks)
    counts = {s: int(np.sum(status == s)) for s in ("bottom_cut", "invalid", "off_grid", "on_grid")}
    counts.update(source_rows=rows, skipped=rows-len(df), aligned=len(df), missing_ticks=missing,
                  empty_ticks=int(np.sum(present == 0))-len(missing), in_zone=int(own.sum()),
                  zone_on_grid=int((valid & own).sum()), shared_zone=int((peers != 0).sum()))
    print(name, counts, flush=True)
    return counts, df.loc[peers != 0, ["tick", "zone_peer_mask"]]


def shared_ticks(a, b, frames, ticks):
    """Both zones have observations in the intersection. This does not match identities."""
    def active(name, other):
        df = frames[name]
        mask = (df.zone_peer_mask & (1 << CAMERAS.index(other))) != 0
        return np.bincount(df.loc[mask, "tick"], minlength=ticks) > 0

    return int(np.sum(active(a, b) & active(b, a)))


def run(tracks, out):
    world = PlazaMap()
    cfg = yaml.safe_load((ROOT / "producer/video_sources.yaml").read_text(encoding="utf8"))
    sources = {s["camera_id"]: s for s in cfg["cameras"]}
    if cfg["site_id"] != world.site or cfg["session_id"] != world.session or set(sources) != set(CAMERAS):
        raise ValueError("Wrong session or camera set")
    out.mkdir(exist_ok=True, parents=True)
    results = dict(site_id=world.site, session_id=world.session, ticks=cfg["timeline"]["ticks"],
                   step_m=world.step, fov=areas(world.visible, world.step), zones=areas(world.zones, world.step),
                   cameras={})
    frames = {}
    for name in CAMERAS:
        clock = ReplayTimeline.from_config(cfg["timeline"], name)
        results["cameras"][name], frames[name] = project_csv(world, name, sources[name], clock, tracks/name, out)
    results["simultaneous_ticks"] = {f"{a}-{b}": shared_ticks(a, b, frames, results["ticks"])
                                     for a, b in combinations(CAMERAS, 2)}
    np.savez_compressed(out/"masks.npz", visible=world.visible, zones=world.zones, step_m=world.step)
    (out/"report.json").write_text(json.dumps(results, indent=2, allow_nan=False)+"\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tracks", type=Path, default=RUNS/"full_35m_7cam")
    parser.add_argument("--out", type=Path, default=RUNS/"gd42")
    args = parser.parse_args()
    run(args.tracks, args.out)
