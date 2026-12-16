"""Read only the reported Kafka offsets and verify the replay against Plaza videos."""

import argparse
from collections import defaultdict
from datetime import datetime, timedelta
import json
from pathlib import Path
from statistics import median
from time import monotonic
from uuid import uuid4

import cv2
from confluent_kafka import Consumer, TopicPartition

from ai_service.config import REPO_ROOT, load_yaml
from producer.plaza_replay import SOURCES, TOPIC, broker, load_sources
from streaming.contracts import encode_event


def cadence(create_times):
    """Kafka producer timestamps in ms, distinct from the synthetic replay epoch."""
    starts = [min(create_times[t]) for t in sorted(create_times)]
    intervals = [b - a for a, b in zip(starts, starts[1:])]
    spans = [max(times) - min(times) for times in create_times.values()]
    return dict(ticks=len(starts), elapsed_ms=starts[-1] - starts[0],
                interval_median_ms=median(intervals) if intervals else None,
                interval_min_ms=min(intervals, default=None),
                interval_max_ms=max(intervals, default=None),
                max_tick_span_ms=max(spans))


def read_offsets(consumer, report, create_times):
    bounds = {int(p): interval for p, interval in report["offsets"].items()}
    if report["topic"] != TOPIC or not bounds:
        raise ValueError("Invalid topic or no offsets")
    for partition, (start, stop) in bounds.items():
        low, high = consumer.get_watermark_offsets(TopicPartition(TOPIC, partition), timeout=10)
        if not low <= start < stop <= high:
            raise ValueError(f"Unavailable offsets for partition {partition}: {low}..{high}")
    consumer.assign([TopicPartition(TOPIC, p, interval[0]) for p, interval in bounds.items()])
    deadline = monotonic() + 20
    while bounds:
        messages = consumer.consume(num_messages=512, timeout=0.25)
        if not messages and monotonic() > deadline:
            raise TimeoutError(f"Kafka timed out, outstanding partitions: {bounds}")
        for message in messages:
            if message.error():
                raise RuntimeError(message.error())
            p, offset = message.partition(), message.offset()
            if p not in bounds:
                continue
            start, stop = bounds[p]
            if not start <= offset < stop:
                raise ValueError(f"Out of range: partition {p} offset {offset}")
            deadline = monotonic() + 20
            row = json.loads(message.value())
            if row["session_id"] == report["session_id"] and row["site_id"] == report["site_id"]:
                create_times[row["tick"]].append(message.timestamp()[1])
                yield p, message.key(), row
            if offset + 1 == stop:
                del bounds[p]
                consumer.pause([TopicPartition(TOPIC, p)])


def verify(records, report, sources, decode_all=False):
    start, stop = report["start_tick"], report["stop_tick"]
    if not sources or not 0 <= start < stop <= min(src.clock.ticks for src in sources.values()):
        raise ValueError("Invalid report interval")
    statistics = {cam: dict(available=0, missing=0, partition=None) for cam in sources}
    probes = {name: [] for name in sources}
    next_tick = dict.fromkeys(sources, start)
    missing = []
    for partition, key, row in records:
        name, tick = row["camera_id"], row["tick"]
        src = sources[name]
        if tick != next_tick[name] or tick >= stop:
            raise ValueError(f"{name}: expected tick {next_tick[name]}, received {tick}")
        if key != name.encode() or (row["site_id"], row["session_id"]) != (report["site_id"], report["session_id"]):
            raise ValueError(f"Wrong key or session at {name}/{tick}")
        encode_event(TOPIC, row)
        stats = statistics[name]
        if stats["partition"] not in (None, partition):
            raise ValueError(f"Changed partition for {name}")
        stats["partition"] = partition
        # Independent of the producer's tick -> source_frame() implementation.
        expected = next((tick + lag for a, b, lag in src.clock.segments if a <= tick + lag < b), None)
        timestamp = src.clock.epoch + timedelta(seconds=tick / src.clock.fps)
        if datetime.fromisoformat(row["timestamp"]) != timestamp:
            raise ValueError(f"Wrong timestamp at {name}/{tick}")
        status = "missing" if expected is None else "available"
        if (row["frame_status"] != status or row["frame_id"] != expected
                or row.get("source_uri") != (src.uri if expected is not None else None)
                or row["zone_id"] != src.zone_id or row["fps_source"] != src.clock.fps
                or row["fps_sampled"] != src.clock.fps
                or (row["width"], row["height"]) != (src.width, src.height)):
            raise ValueError(f"Wrong source at {name}/{tick}")
        if expected is None:
            missing.append(dict(camera_id=name, tick=tick, timestamp=row["timestamp"]))
        elif decode_all or tick in (start, (start + stop) // 2, stop - 1, 8377, 8378, 8379):
            probes[name].append(expected)
        stats[status] += 1
        next_tick[name] += 1
    total = len(sources) * (stop - start)
    if report["delivered"] != total or any(t != stop for t in next_tick.values()):
        raise ValueError(f"Incomplete replay: {next_tick}")
    for name, stats in statistics.items():
        if report["missing"][name] != stats["missing"]:
            raise ValueError(f"Wrong missing count: {name}")
    return dict(records=total, available=total - len(missing), missing=missing, cameras=statistics), probes


def check_images(source, ids):
    if not ids:
        return 0
    cap = cv2.VideoCapture(str(REPO_ROOT / source.uri))
    try:
        for frame in ids:
            if round(cap.get(cv2.CAP_PROP_POS_FRAMES)) != frame:
                if not cap.set(cv2.CAP_PROP_POS_FRAMES, frame):
                    raise ValueError(f"Cannot seek {source.camera_id}/{frame}")
            ok, image = cap.read()
            if (not ok or round(cap.get(cv2.CAP_PROP_POS_FRAMES)) != frame + 1
                    or image.shape[:2] != (source.height, source.width)):
                raise ValueError(f"Cannot decode {source.camera_id}/{frame}")
    finally:
        cap.release()
    return len(ids)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--decode-all", action="store_true", help="Read every referenced image instead of sampling")
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf8"))
    cfg = load_yaml(SOURCES)
    if report["site_id"] != cfg["site_id"]:
        raise ValueError("Wrong site")
    sources = load_sources(cfg, report.get("cameras"))
    consumer = Consumer({"bootstrap.servers": broker(), "group.id": f"check-{uuid4().hex}",
                         "enable.auto.commit": False, "auto.offset.reset": "error"})
    try:
        create_times = defaultdict(list)
        records = read_offsets(consumer, report, create_times)
        result, probes = verify(records, report, sources, args.decode_all)
        result["cadence"] = cadence(create_times)
    finally:
        consumer.close()
    for cam, ids in probes.items():
        count = check_images(sources[cam], ids)
        result["cameras"][cam]["decoded"] = count
        print(cam, result["cameras"][cam], flush=True)
    out = args.report.with_suffix(".verified.json")
    result["missing_events"] = result.pop("missing")
    out.write_text(json.dumps({**report, **result}, indent=2), encoding="utf8")
    print(result["records"], "records OK,", result["available"], "available,", result["missing_events"])


if __name__ == "__main__":
    main()
