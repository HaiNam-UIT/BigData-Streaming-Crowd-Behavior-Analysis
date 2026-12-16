"""Build a compact camera time series from the full-session tracking run."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

DIRECTIONS = ("IN", "OUT", "FORWARD", "REVERSE")


def ticks(frames, segments, stop):
    result = np.full(len(frames), -1, dtype=int)
    for start, end, offset in segments:
        valid = (frames >= start) & (frames < end)
        result[valid] = frames[valid] - offset
    return np.where((result >= 0) & (result < stop), result, -1)


def aggregate(camera, length, segments, tracks, events, zone, stop, period=100):
    source = np.arange(length)
    timeline = ticks(source, segments, stop)
    observed = timeline[timeline >= 0]
    if len(observed) != len(np.unique(observed)):
        raise ValueError("Overlapping timestamps")
    lives = tracks[tracks.zone_id == zone].groupby("frame_id").track_id.nunique()
    grid = pd.DataFrame(index=np.arange(stop))
    grid["occupancy"] = lives.reindex(source[timeline >= 0], fill_value=0).set_axis(observed)
    cam_events = events[events.camera_id == camera]
    if not cam_events.direction.isin(DIRECTIONS).all():
        raise ValueError("Unknown direction")
    for direction in DIRECTIONS:
        ids = cam_events.loc[cam_events.direction == direction, "frame_id"].to_numpy()
        mapped = ticks(ids, segments, stop)
        grid[direction] = np.bincount(mapped[mapped >= 0], minlength=stop)
    windows = grid.groupby(grid.index // period)
    result = windows.agg({"occupancy": "mean", **{k: "sum" for k in DIRECTIONS}})
    result["observed_ticks"] = windows.occupancy.count()
    result.loc[result.observed_ticks != period, ["occupancy", *DIRECTIONS]] = np.nan
    result["camera_id"] = camera
    result["zone_id"] = zone
    result["start_tick"] = result.index * period
    return result[result.start_tick + period <= stop]


def run(run_dir, events_file, config, out):
    timeline = yaml.safe_load(config.read_text(encoding="utf8"))["timeline"]
    if timeline["fps"] != 10:
        raise ValueError("This experiment assumes 10 fps")
    events = pd.read_csv(events_file)
    if set(events.camera_id) != set(timeline["segments"]):
        raise ValueError("Expected session_events.csv for all cameras")
    tables = []
    for cam, segments in timeline["segments"].items():
        folder = run_dir / cam
        meta = json.loads((folder / "run_metadata.json").read_text(encoding="utf8"))
        df = pd.read_csv(folder / "tracking_results.csv",
                         usecols=["camera_id", "frame_id", "track_id", "zone_id"])
        zone = meta["stats"]["zone"]
        if (meta["info"]["source_fps"] != 10 or meta["frames"] != meta["info"]["total_frames"]
                or len(df) != meta["stats"]["detections"] or not df.camera_id.eq(cam).all()
                or set(df.zone_id.dropna()) != {zone}):
            raise ValueError(f"Unexpected tracking data for {cam}")
        tables.append(aggregate(cam, meta["frames"], segments, df, events, zone, timeline["ticks"]))
    out.parent.mkdir(parents=True, exist_ok=True)
    table = pd.concat(tables, ignore_index=True)
    table.to_csv(out, index=False)
    print(table.groupby("camera_id").occupancy.agg(["size", "count", "mean"]))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run-dir", type=Path, default=Path("artifacts/runs/full_35m_7cam"))
    p.add_argument("--events-file", type=Path, default=Path("artifacts/runs/gd1_10/current/session_events.csv"))
    p.add_argument("--config", type=Path, default=Path("producer/video_sources.yaml"))
    p.add_argument("--out", type=Path, default=Path("artifacts/runs/train_v1/plaza_10s.csv"))
    run(**vars(p.parse_args()))
