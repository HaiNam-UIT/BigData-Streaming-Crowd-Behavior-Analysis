"""Compare latest committed Spark updates with the actual GD3.4 Kafka deliveries."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import json
from math import isclose
from pathlib import Path
from uuid import uuid4

from confluent_kafka import Consumer

from evaluation.check_camera_events import read_events
from producer.plaza_replay import broker
from streaming.crowd_stream_job import TOPICS, topology


def utc(value):
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def latest(directory):
    rows = {}
    for batch in sorted((directory / "updates").glob("[0-9]*")):
        if not (batch / "_SUCCESS").exists():
            continue
        seen = set()
        for part in batch.glob("part-*.json"):
            with part.open(encoding="utf8") as stream:
                for row in map(json.loads, stream):
                    key = row["camera_id"], utc(row["window_start"])
                    if key in seen:
                        raise ValueError(f"Repeated window in {batch}: {key}")
                    seen.add(key)
                    rows[key] = row
    return rows


def reference(records, owners):
    buckets = defaultdict(lambda: defaultdict(list))
    for topic, row in records:
        if topic == "zone-crossings":
            point = utc(row["timestamp"])
        else:
            point = utc(row["window_start"])
        cam = row["camera_id"] if topic != "zone-state" else owners[row["zone_id"]]
        buckets[cam, point.replace(second=0, microsecond=0)][topic].append(row)
    for key, group in buckets.items():
        metrics = sorted(group["camera-metrics"], key=lambda r: utc(r["window_start"]))
        snapshots = group["zone-state"]
        if len(snapshots) != 1 or not metrics:
            raise ValueError(f"Incomplete GD3.4 data at {key}")
        snapshot = snapshots[0]
        counts = [m for m in metrics if m["frames_observed"]]
        n = sum(m["frames_observed"] for m in counts)
        hits = group["zone-crossings"]
        directions = Counter(r["direction"] for r in hits)
        lines = Counter((r["line_id"], r["edge_id"]) for r in hits)
        yield key, dict(camera_windows=len(metrics), zone_windows=1, frames_observed=n,
                        frames_missing=sum(m["frames_missing"] for m in metrics),
                        person_count_avg=sum(m["person_count_avg"] * m["frames_observed"] for m in counts) / n if n else None,
                        person_count_end=counts[-1]["person_count_end"] if n else None,
                        person_count_max=max((m["person_count_max"] for m in counts), default=None),
                        zone_id=snapshot["zone_id"], occupancy=snapshot["occupancy"],
                        reported_inflow=snapshot["inflow"], reported_outflow=snapshot["outflow"],
                        inflow=directions["IN"], outflow=directions["OUT"],
                        forward=directions["FORWARD"], reverse=directions["REVERSE"],
                        lines=[dict(line_id=line, edge_id=edge, count=v) for (line, edge), v in sorted(lines.items())])


def verify(directory, summary):
    session = summary["session"]
    site, owners, _ = topology()
    selected = session.get("cameras", list(owners.values()))
    owners = {z: c for z, c in owners.items() if c in selected}
    consumer = Consumer({"bootstrap.servers": broker(), "group.id": "verify-" + uuid4().hex,
                         "enable.auto.commit": False, "auto.offset.reset": "error"})
    try:
        records = [(t, r) for t in TOPICS for r in read_events(consumer, t, summary["analytics"][t], session)]
    finally:
        consumer.close()
    expected = dict(reference(records, owners))
    actual = latest(directory)
    if not expected or set(expected) != set(actual) or {k[0] for k in actual} != set(owners.values()):
        raise ValueError(f"Missing or unexpected windows: {set(expected) ^ set(actual)}")
    for key, fields in expected.items():
        row = actual[key]
        if (row["site_id"] != site or row["session_id"] != session["session_id"]
                or utc(row["window_end"]) != key[1] + timedelta(minutes=1)):
            raise ValueError(f"Wrong session or time at {key}")
        for field, value in fields.items():
            if field == "person_count_avg" and value is not None and row[field] is not None:
                if isclose(value, row[field], abs_tol=.000050001):
                    continue
            if value != row[field]:
                raise ValueError(f"{key}: {field} expected {value}, got {row[field]}")
        if fields["frames_observed"] and any(row[k] != row["reported_" + k] for k in ("inflow", "outflow")):
            raise ValueError(f"Crossings disagree with zone-state at {key}")
    cameras = {}
    for cam in sorted(owners.values()):
        values = [actual[k] for k in sorted(actual) if k[0] == cam]
        counts = {k: sum(v[k] for v in values) for k in
                  ("frames_observed", "frames_missing", "inflow", "outflow", "forward", "reverse")}
        cameras[cam] = dict(**counts, occupancy=[v["occupancy"] for v in values])
    progress = [json.loads(line) for line in (directory / "progress.jsonl").read_text().splitlines()]
    return dict(session=session, inputs=dict(Counter(t for t, _ in records)), windows=len(actual),
                cameras=cameras, progress=progress)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="Root used by crowd_stream_job")
    parser.add_argument("runs", nargs="+", type=Path, help="Worker output directories")
    args = parser.parse_args()
    for run in args.runs:
        data = json.loads((run / "summary.json").read_text(encoding="utf8"))
        path = args.out / data["session"]["session_id"]
        report = verify(path, data)
        (path / "verified.json").write_text(json.dumps(report, indent=2), encoding="utf8")
        print(run.name, report["inputs"], report["windows"], "windows OK")
