"""Replay the GD3 worker crossing logic on shared ticks, independent of zone fusion."""
import json

import pandas as pd

from ai_service.virtual_line import CrossingTracker, LineCountingConfig, load_lines_from_dict
from spatial.plaza import CAMERAS


def tracked_points(path, cam, clock, geometry, meta, detector="yolo11n"):
    columns = ["frame_id", "track_id", "bottom_center_x", "bottom_center_y", "bbox_y1"]
    df = pd.read_csv(path, usecols=columns + ["site_id", "session_id", "camera_id", "detector",
                                            "tracker", "frame_width", "frame_height"])
    if (len(df) != meta["source_rows"] or not df.frame_id.is_monotonic_increasing
            or df.duplicated(["frame_id", "track_id"]).any()
            or not (df.camera_id.eq(cam) & df.site_id.eq(geometry["site_id"])
                    & df.session_id.eq(geometry["session_id"]) & df.detector.eq(detector)
                    & df.tracker.eq("bytetrack.yaml") & df.frame_width.eq(960)
                    & df.frame_height.eq(540)).all()):
        raise ValueError(f"Unexpected tracking input for {cam}")
    ticks = {f: t for t in range(clock.ticks) if (f := clock.source_frame(t)) is not None}
    mapped = df.frame_id.map(ticks)
    if mapped.count() != meta["aligned"]:
        raise ValueError(f"Alignment differs from GD4.2 for {cam}")
    for frame, tid, x, y, top in df[columns].itertuples(index=False, name=None):
        if frame in ticks:
            yield cam, ticks[frame], tid, x, y, top


def session_tracks(directory, clocks, geometry, meta, detector="yolo11n"):
    for cam in CAMERAS:
        yield from tracked_points(directory / cam / "tracking_results.csv", cam, clocks[cam],
                                  geometry, meta["cameras"][cam], detector)


def worker_tracks(path, clocks):
    with path.open(encoding="utf8") as stream:
        for line in stream:
            frame = json.loads(line)
            cam, tick = frame["camera_id"], frame["tick"]
            if frame["frame_id"] != clocks[cam].source_frame(tick):
                raise ValueError(f"Worker frame mismatch at {cam} {tick}")
            for track in frame["tracks"]:
                yield cam, tick, track["track_id"], *track["bottom_center_xy"], track["bbox_xyxy"][1]


def crossings(tracks, geometry, clocks, session_id, *, include_confirmation=False):
    lines = load_lines_from_dict(geometry)
    by_camera = {c: [line for line in lines if line.camera_id == c] for c in CAMERAS}
    cfg = LineCountingConfig(fps=clocks[CAMERAS[0]].fps, **geometry["line_counting"])
    states, rows = {}, []
    for cam, tick, tid, x, y, top in tracks:
        for line in by_camera[cam]:
            key = cam, line.line_id, tid
            if key not in states:
                states[key] = CrossingTracker(line, cfg)
            event = states[key].update(tick, x, y, "", geometry["site_id"], session_id, tid, top=top)
            if event is not None:
                t = event.frame_id
                row = (t, cam, clocks[cam].source_frame(t), tid, event.line_id, event.direction)
                rows.append((*row, tick) if include_confirmation else row)
    columns = ["tick", "camera_id", "frame_id", "track_id", "line_id", "direction"]
    if include_confirmation:
        columns.append("confirmed_tick")
    return pd.DataFrame(rows, columns=columns).sort_values(["tick", "camera_id", "line_id", "track_id"])
