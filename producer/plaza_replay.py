"""Publish synchronized Plaza frame references, one record per camera per tick."""

import argparse
from dataclasses import dataclass, replace
from datetime import timedelta, timezone
import json
import math
import os
from pathlib import Path
from time import perf_counter, sleep
from uuid import uuid4

from confluent_kafka import Producer
from dotenv import load_dotenv

from ai_service.config import REPO_ROOT, load_yaml
from ai_service.preprocessing import ReplayTimeline, read_video_info
from streaming.contracts import PARTITIONER, PARTITIONS, encode_event

SOURCES = REPO_ROOT / "producer/video_sources.yaml"
TOPIC = "camera-frames"


@dataclass(frozen=True)
class Source:
    camera_id: str
    zone_id: str
    uri: str
    clock: ReplayTimeline
    width: int
    height: int


def load_sources(cfg, cameras=None):
    sources = {}
    names = set(cfg["timeline"]["segments"])
    selected = names if cameras is None else set(cameras)
    if not selected or not selected <= names or (cameras is not None and len(selected) != len(cameras)):
        raise ValueError("Expected distinct camera IDs from the timeline")
    for camera in cfg["cameras"]:
        name = camera["camera_id"]
        if name not in selected:
            continue
        if name in sources:
            raise ValueError(f"Duplicate camera {name}")
        clock = ReplayTimeline.from_config(cfg["timeline"], name)
        path = (REPO_ROOT / camera["file"]).resolve()
        uri = path.relative_to(REPO_ROOT).as_posix()
        info = read_video_info(path)
        if (not math.isclose(info["source_fps"], clock.fps, abs_tol=1e-5)
                or min(info["width"], info["height"]) <= 0
                or clock.segments[-1][1] > info["total_frames"]):
            raise ValueError(f"Video does not match the timeline: {uri}")
        sources[name] = Source(name, camera["zone_id"], uri, clock, info["width"], info["height"])
    if set(sources) != selected or {c["camera_id"] for c in cfg["cameras"]} != names:
        raise ValueError("Camera list must match the timeline")
    return sources


def session_sources(cfg, report):
    """Keep the base timeline immutable. Only a named GD6.3 run can inject a gap."""
    sources = load_sources(cfg, report.get("cameras"))
    if "test_gap" in report:
        camera, start, stop = report["test_gap"]
        if (not report["session_id"].startswith("gd63-") or camera not in sources
                or not report["start_tick"] < start < stop < report["stop_tick"]):
            raise ValueError("Expected a bounded GD6.3 camera outage")
        sources[camera] = with_gap(sources[camera], start, stop)
    return sources


def with_gap(source, start, stop):
    if not 0 <= start < stop <= source.clock.ticks:
        raise ValueError("Invalid outage interval")
    parts = []
    for a, b, lag in source.clock.segments:
        for left, right in ((a, min(b, start+lag)), (max(a, stop+lag), b)):
            if left < right:
                parts.append((left, right, lag))
    return replace(source, clock=replace(source.clock, segments=tuple(parts)))


def frame_event(source, tick, site, session):
    clock = source.clock
    if not 0 <= tick < clock.ticks:
        raise ValueError("Tick outside replay")
    frame = clock.source_frame(tick)
    ts = clock.epoch.astimezone(timezone.utc) + timedelta(seconds=tick / clock.fps)
    return dict(site_id=site, session_id=session, camera_id=source.camera_id,
                zone_id=source.zone_id, tick=tick, timestamp=ts.isoformat(),
                frame_status="missing" if frame is None else "available",
                frame_id=frame, source_uri=None if frame is None else source.uri,
                source_type="group_recorded", width=source.width, height=source.height,
                fps_source=clock.fps, fps_sampled=clock.fps)


def broker():
    load_dotenv(REPO_ROOT / ".env")
    port = os.getenv("KAFKA_HOST_PORT", "9092")
    return os.getenv("KAFKA_BOOTSTRAP_SERVERS", f"127.0.0.1:{port}")


class Delivery:
    def __init__(self):
        self.count = 0
        self.offsets = {}
        self.error = None

    def __call__(self, error, message):
        if error:
            self.error = str(error)
            return
        self.count += 1
        offset = message.offset()
        bounds = self.offsets.setdefault(message.partition(), [offset, offset])
        bounds[1] = offset + 1

    def check(self):
        if self.error:
            raise RuntimeError(f"Kafka delivery failed: {self.error}")


def publish(cfg, sources, session, start, stop, speed, producer):
    fps = cfg["timeline"]["fps"]
    if not 0 <= start < stop <= cfg["timeline"]["ticks"] or not session.strip():
        raise ValueError("Invalid replay range or empty session")
    if not math.isfinite(speed) or speed < 0:
        raise ValueError("Use a positive speed or 0 for an unpaced replay")
    delivery = Delivery()
    missing = {name: 0 for name in sources}
    interval = 1 / (fps * speed) if speed else 0
    # Validate configuration before starting the wall clock.
    for source in sources.values():
        encode_event(TOPIC, frame_event(source, start, cfg["site_id"], session))
    begin = perf_counter()
    try:
        for tick in range(start, stop):
            due = begin + (tick - start) * interval
            producer.poll(0)
            while (remaining := due - perf_counter()) > 0:
                sleep(remaining)
            delivery.check()
            for source in sources.values():
                event = frame_event(source, tick, cfg["site_id"], session)
                key, value = encode_event(TOPIC, event)
                missing[source.camera_id] += int(event["frame_status"] == "missing")
                while True:
                    try:
                        producer.produce(TOPIC, key=key, value=value, on_delivery=delivery)
                        break
                    except BufferError:
                        producer.poll(0.1)
                        delivery.check()
    finally:
        pending = producer.flush(35)
    delivery.check()
    elapsed = perf_counter() - begin
    expected = (stop - start) * len(sources)
    if pending or delivery.count != expected:
        raise RuntimeError(f"Delivered {delivery.count}/{expected}, pending {pending}")
    return dict(topic=TOPIC, site_id=cfg["site_id"], session_id=session,
                cameras=list(sources),
                start_tick=start, stop_tick=stop, fps=fps, speed=speed,
                delivered=delivery.count, missing=missing, offsets=delivery.offsets,
                elapsed_s=elapsed, events_per_s=delivery.count / elapsed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-tick", type=int, default=0)
    parser.add_argument("--ticks", type=int, help="Default: rest of timeline")
    parser.add_argument("--speed", type=float, default=1, help="1 for real time, 0 for unpaced")
    parser.add_argument("--session-id", help="Default: unique session per replay")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--cameras", nargs="+", help="Subset of configured camera IDs")
    args = parser.parse_args()
    cfg = load_yaml(SOURCES)
    sources = load_sources(cfg, args.cameras)
    stop = cfg["timeline"]["ticks"] if args.ticks is None else args.start_tick + args.ticks
    uid = uuid4().hex
    session = args.session_id if args.session_id is not None else f"{cfg['session_id']}-{uid}"
    report = args.report or REPO_ROOT / "artifacts/runs/gd3_2" / uid / "delivery.json"
    if report.exists():
        parser.error(f"Report already exists: {report}. Choose a fresh path to preserve previous offsets.")
    report.parent.mkdir(parents=True, exist_ok=True)
    producer = Producer({"bootstrap.servers": broker(), "enable.idempotence": True,
                         "partitioner": PARTITIONER, "linger.ms": 5, "message.timeout.ms": 30000,
                         "queue.buffering.max.messages": 5000, "allow.auto.create.topics": False})
    topic = producer.list_topics(timeout=10).topics.get(TOPIC)
    if not topic or len(topic.partitions) != PARTITIONS:
        raise RuntimeError(f"Initialize {TOPIC} with {PARTITIONS} partitions first")
    print(f"session={session} ticks=[{args.start_tick},{stop}) speed={args.speed}", flush=True)
    result = publish(cfg, sources, session, args.start_tick, stop, args.speed, producer)
    report.write_text(json.dumps(result, indent=2), encoding="utf8")
    print(f"Delivered {result['delivered']} in {result['elapsed_s']:.3f}s. Report {report}")


if __name__ == "__main__":
    main()
