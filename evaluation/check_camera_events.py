"""Read GD3.4 offsets back from Kafka and reconcile against GD3.3 tracking."""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime, timedelta
import json
from pathlib import Path
from time import monotonic
from uuid import uuid4

from confluent_kafka import Consumer, TopicPartition
import pandas as pd

from ai_service.config import DEFAULT_CONFIG_PATH, load_yaml
from ai_service.virtual_line import (LineCountingConfig, count_crossings, load_lines_from_dict,
                                     load_zones_from_dict)
from evaluation.check_inference_worker import audit
from producer.plaza_replay import broker
from streaming.contracts import encode_event
from workers.camera_events import GEOMETRY, TOPICS


def read_events(consumer, topic, delivery, session):
    bounds = {int(p): interval for p, interval in delivery["offsets"].items()}
    if not bounds:
        if delivery["count"]:
            raise ValueError("Missing delivery offsets")
        return
    for p, (start, stop) in bounds.items():
        low, high = consumer.get_watermark_offsets(TopicPartition(topic, p), timeout=10)
        if not low <= start < stop <= high:
            raise ValueError(f"Unavailable offsets on {topic}/{p}")
    consumer.assign([TopicPartition(topic, p, a) for p, (a, _) in bounds.items()])
    deadline = monotonic() + 20
    received = 0
    keys = {}
    while bounds:
        if monotonic() > deadline:
            raise TimeoutError(f"Waiting for {topic} {bounds}")
        msg = consumer.poll(.25)
        if msg is None:
            continue
        if msg.error():
            raise RuntimeError(msg.error())
        p = msg.partition()
        if p not in bounds:
            continue
        start, stop = bounds[p]
        if not start <= msg.offset() < stop:
            raise ValueError("Unexpected Kafka offset")
        deadline = monotonic() + 20
        row = json.loads(msg.value())
        if all(row[k] == session[k] for k in ("site_id", "session_id")):
            key, _ = encode_event(topic, row)
            if key != msg.key() or keys.setdefault(key, p) != p:
                raise ValueError(f"Unexpected key or partition for {topic}")
            received += 1
            yield row
        if msg.offset() + 1 == stop:
            del bounds[p]
            consumer.pause([TopicPartition(topic, p)])
    if received != delivery["count"]:
        raise ValueError(f"Delivery count mismatch on {topic}")


def reference(rows, zone, geometry, camera_seconds):
    """Recompute snapshots by grouping frames and use the CSV counting path for lines."""
    first = rows[0]
    camera, fps = first["camera_id"], first["fps_sampled"]
    identity = {k: first[k] for k in ("site_id", "session_id")}
    points = []
    frames = {}
    for row in rows:
        frames[row["tick"]] = row["frame_id"]
        for t in row["tracks"]:
            x, y = t["bottom_center_xy"]
            points.append(dict(frame_id=row["tick"], timestamp=row["timestamp"], track_id=t["track_id"],
                               bottom_center_x=x, bottom_center_y=y,
                               bbox_y1=t["bbox_xyxy"][1] if "bbox_xyxy" in t else None))
    lines = [line for line in load_lines_from_dict(geometry) if line.camera_id == camera]
    events = count_crossings(pd.DataFrame(points), lines, **identity,
                             cfg=LineCountingConfig(fps=fps, **geometry["line_counting"]))
    for event in events:
        data = asdict(event)
        del data["count"]
        data["frame_id"] = frames[event.frame_id]
        yield "zone-crossings", data
    for topic, seconds in (("camera-metrics", camera_seconds),
                           ("zone-state", geometry["zone_occupancy"]["window_seconds"])):
        groups = defaultdict(list)
        for row in rows:
            groups[row["tick"] // round(seconds * fps)].append(row)
        for group in groups.values():
            start = group[0]["timestamp"]
            end = (datetime.fromisoformat(group[-1]["timestamp"]) + timedelta(seconds=1 / fps)).isoformat()
            window = dict(**identity, window_start=start, window_end=end)
            seen = [r for r in group if r["frame_status"] == "available"]
            if topic == "camera-metrics":
                counts = [r["detection_count"] for r in seen]
                yield topic, dict(**window, camera_id=camera, frames_observed=len(seen),
                                  frames_missing=len(group) - len(seen), person_count_max=max(counts, default=None),
                                  person_count_end=counts[-1] if counts else None,
                                  person_count_avg=round(sum(counts) / len(counts), 2) if counts else None)
            else:
                directions = Counter(e.direction for e in events if start <= e.timestamp < end)
                occupancy = sum(zone.contains(*t["bottom_center_xy"]) for t in seen[-1]["tracks"]) if seen else None
                yield topic, dict(**window, zone_id=zone.zone_id, occupancy=occupancy,
                                  inflow=directions["IN"] if seen else None,
                                  outflow=directions["OUT"] if seen else None)


def check(path):
    frames = audit(path)
    summary = json.loads((path / "summary.json").read_text(encoding="utf8"))
    session = summary["session"]
    geometry = load_yaml(GEOMETRY)
    seconds = load_yaml(DEFAULT_CONFIG_PATH)["output"]["metrics_window_seconds"]
    zones = [z for z in load_zones_from_dict(geometry) if z.camera_id in summary["cameras"]]
    by_zone = {z.zone_id: z.camera_id for z in zones}
    actual = {topic: [] for topic in TOPICS}
    consumer = Consumer({"bootstrap.servers": broker(), "group.id": f"audit-{uuid4().hex}",
                         "enable.auto.commit": False, "auto.offset.reset": "error"})
    try:
        for topic in TOPICS:
            actual[topic].extend(read_events(consumer, topic, summary["analytics"][topic], session))
    finally:
        consumer.close()
    cameras = {}
    for zone in sorted(zones, key=lambda z: z.camera_id):
        # Keep one camera in memory when checking longer runs.
        with (path / "frames.jsonl").open(encoding="utf8") as stream:
            rows = [r for r in map(json.loads, stream) if r["camera_id"] == zone.camera_id]
        expected = defaultdict(list)
        for topic, row in reference(rows, zone, geometry, seconds):
            expected[topic].append(row)
        for topic in TOPICS:
            subset = [r for r in actual[topic] if r.get("camera_id", by_zone.get(r.get("zone_id"))) == zone.camera_id]
            if topic == "zone-crossings":
                def order(r):
                    return r["line_id"], r["track_id"], r["frame_id"]
                subset.sort(key=order)
                expected[topic].sort(key=order)
            if subset != expected[topic]:
                raise ValueError(f"Mismatch for {topic} on {zone.camera_id}")
        directions = Counter(e["direction"] for e in expected["zone-crossings"])
        cameras[zone.camera_id] = dict(observed=sum(r["frames_observed"] for r in expected["camera-metrics"]),
                                       occupancy=[w["occupancy"] for w in expected["zone-state"]],
                                       directions={d: directions[d] for d in ("IN", "OUT", "FORWARD", "REVERSE")})
    for topic, records in actual.items():
        if any(r.get("camera_id", by_zone.get(r.get("zone_id"))) not in cameras for r in records):
            raise ValueError(f"Unknown camera on {topic}")
    return dict(session=session, frames=frames, elapsed_s=summary["elapsed_s"],
                batch_processing_ms=summary["batch_processing_ms"], codec=summary["codec"],
                verified={k: len(v) for k, v in actual.items()}, cameras=cameras)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    report = check(args.directory)
    (args.directory / "verified.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(report["verified"], report["frames"])
