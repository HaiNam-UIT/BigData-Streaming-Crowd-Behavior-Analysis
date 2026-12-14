"""Audit GD3.3 against the configured timeline without loading YOLO or all tracks."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from ai_service.config import DEFAULT_CONFIG_PATH, load_yaml
from producer.plaza_replay import SOURCES, frame_event, load_sources


def track_ids(row):
    ids = set()
    for track in row["tracks"]:
        tid = track["track_id"]
        x1, y1, x2, y2 = track["bbox_xyxy"]
        if not (type(tid) is int and tid > 0 and tid not in ids
                and 0 <= x1 < x2 <= row["frame_width"] and 0 <= y1 < y2 <= row["frame_height"]
                and track["bottom_center_xy"] == [(x1 + x2) / 2, y2]
                and 0 <= track["confidence"] <= 1):
            raise ValueError(f"Invalid track {tid} at {row['camera_id']}/{row['tick']}")
        ids.add(tid)
    return ids


def audit(directory):
    summary = json.loads((directory / "summary.json").read_text(encoding="utf8"))
    session = summary["session"]
    cfg = load_yaml(SOURCES)
    sources = load_sources(cfg, session.get("cameras"))
    width = load_yaml(DEFAULT_CONFIG_PATH)["video"]["resize_width"]
    counts = {k: Counter(ticks=0, missing=0, empty=0, detections=0, tracks=0) for k in sources}
    batches = Counter()
    digest = hashlib.sha256()
    last, gaps, pending = {}, [], {}
    with (directory / "frames.jsonl").open("rb") as stream:
        for tick in range(session["start_tick"], session["stop_tick"]):
            size = 0
            for name, src in sources.items():
                line = stream.readline()
                digest.update(line)
                row = json.loads(line)
                expected = frame_event(src, tick, cfg["site_id"], session["session_id"])
                if (any(row[k] != v for k, v in expected.items()) or row["frame_width"] != width
                        or row["frame_height"] != round(src.height * width / src.width)):
                    raise ValueError(f"Timeline or size mismatch at {name}/{tick}")
                ids = track_ids(row)
                missing = expected["frame_status"] == "missing"
                n = row["detection_count"]
                if missing:
                    if n is not None or ids:
                        raise ValueError(f"Unexpected observations at {name}/{tick}")
                    gap = dict(camera=name, tick=tick)
                    gaps.append(gap)
                    pending[name] = gap
                else:
                    if type(n) is not int or n < len(ids):
                        raise ValueError(f"Invalid detection count at {name}/{tick}")
                    size += 1
                    if name in pending and name in last:
                        before = last[name]
                        pending.pop(name).update(before=len(before), after=len(ids), shared=len(ids & before))
                    last[name] = ids
                counts[name].update(ticks=1, missing=int(missing), empty=int(n == 0),
                                    detections=n or 0, tracks=len(ids))
            batches[str(size)] += 1
        if stream.read(1) or counts != summary["cameras"] or dict(batches) != summary["batches"]:
            raise ValueError("Unexpected extra rows or inconsistent summary")
    totals = {k: sum(c[k] for c in counts.values()) for k in next(iter(counts.values()))}
    frames = totals["ticks"] - totals["missing"]
    return dict(rows=totals["ticks"], images=frames, empty=totals["empty"], gaps=gaps,
                detections=totals["detections"], tracks=totals["tracks"],
                images_per_second=frames / summary["elapsed_s"], sha256=digest.hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(audit(parser.parse_args().directory), indent=2))
