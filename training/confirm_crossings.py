"""Recover when each GD4.4 event became observable from the saved V7 tracks."""
import argparse
import json
from pathlib import Path

import pandas as pd

from ai_service.config import load_yaml
from ai_service.preprocessing import ReplayTimeline
from evaluation.plaza_crossings import crossings, session_tracks
from spatial.plaza import CAMERAS, ROOT

RUNS = ROOT / "artifacts/runs"
SERIES = RUNS / "cam07_review/v7/series"
OUTPUT = RUNS / "gd51"


def confirm(tracks, series, out):
    cfg = load_yaml(ROOT / "producer/video_sources.yaml")
    geometry = load_yaml(ROOT / "configs/geometry.yaml")
    clocks = {c: ReplayTimeline.from_config(cfg["timeline"], c) for c in CAMERAS}
    meta = json.loads((tracks / "projections/report.json").read_bytes())
    stream = session_tracks(tracks / "tracks", clocks, geometry, meta, detector="plaza-yolo26n-v7")
    events = crossings(stream, geometry, clocks, geometry["session_id"], include_confirmation=True)
    expected = pd.read_parquet(series / "crossings.parquet")
    keys = ["camera_id", "tick", "line_id", "track_id", "direction", "frame_id"]
    pd.testing.assert_frame_equal(events[keys].sort_values(keys).reset_index(drop=True),
                                  expected[keys].sort_values(keys).reset_index(drop=True), check_dtype=False)
    out.mkdir(exist_ok=True, parents=True)
    events.to_csv(out / "confirmations.csv", index=False)
    print("Verified events:", len(events), "confirmed in later bin:",
          (events.tick // 100 != events.confirmed_tick // 100).sum())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tracks", type=Path, default=RUNS / "gd44_v7")
    parser.add_argument("--series", type=Path, default=SERIES)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    confirm(**vars(parser.parse_args()))
