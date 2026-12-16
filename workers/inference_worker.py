"""GD3.3: consume aligned camera references, call FastAPI and track locally."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from pathlib import Path
from time import perf_counter, time_ns
from types import SimpleNamespace
from uuid import uuid4

import cv2
import httpx
import numpy as np
from confluent_kafka import Consumer

from ai_service.config import DEFAULT_CONFIG_PATH, REPO_ROOT, load_yaml
from ai_service.detection_api import FrameResult, MAX_BATCH
from producer.plaza_replay import SOURCES, TOPIC, broker, load_sources
from workers.frame_stream import TickBuffer, consume_ticks, subscribe


class Camera:
    """One decoder and one tracker for a single (site, session, camera)."""

    def __init__(self, source, width):
        from ultralytics.engine.results import Boxes
        from ultralytics.trackers.byte_tracker import BYTETracker
        from ultralytics.utils.checks import check_yaml

        self.source = source
        self.size = (width, round(source.height * width / source.width))
        self.boxes = Boxes
        args = SimpleNamespace(**load_yaml(Path(check_yaml("bytetrack.yaml"))))
        self.tracker = BYTETracker(args)
        self.capture = None
        self.stats = Counter(ticks=0, missing=0, empty=0, detections=0, tracks=0)

    def close(self):
        if self.capture is not None:
            self.capture.release()

    def image(self, event, codec):
        # Only open the validated local source, never a URI supplied by Kafka.
        if self.capture is None:
            self.capture = cv2.VideoCapture(str(REPO_ROOT / self.source.uri), cv2.CAP_FFMPEG,
                                            [cv2.CAP_PROP_N_THREADS, 1])
        cap = self.capture
        frame_id = event["frame_id"]
        if round(cap.get(cv2.CAP_PROP_POS_FRAMES)) != frame_id:
            if not cap.set(cv2.CAP_PROP_POS_FRAMES, frame_id):
                raise OSError(f"Seek failed: {self.source.camera_id}/{frame_id}")
        ok, frame = cap.read()
        if not ok or round(cap.get(cv2.CAP_PROP_POS_FRAMES)) != frame_id + 1:
            raise OSError(f"Decode failed: {self.source.camera_id}/{frame_id}")
        resized = cv2.resize(frame, self.size, interpolation=cv2.INTER_AREA)
        params = [cv2.IMWRITE_PNG_COMPRESSION, 1] if codec == "png" else [cv2.IMWRITE_JPEG_QUALITY, 90]
        ok, data = cv2.imencode("." + codec, resized, params)
        if not ok:
            raise OSError("Cannot encode frame")
        self.latest = data.tobytes()
        return self.latest

    def update(self, event, result):
        missing = event["frame_status"] == "missing"
        if missing != (result is None):
            raise ValueError("Inconsistent detection status")
        detections = [] if missing else result.detections
        raw = np.asarray([[*d.xyxy, d.confidence, 0] for d in detections], dtype=np.float32).reshape(-1, 6)
        width, height = self.size
        # Advance the Kalman clock once on missing ticks, without fabricating observations.
        tracks = self.tracker.update(self.boxes(raw, (height, width)))
        output = []
        for x1, y1, x2, y2, tid, score, _, _ in tracks.tolist():
            x1, x2 = max(0, x1), min(width, x2)
            y1, y2 = max(0, y1), min(height, y2)
            output.append(dict(track_id=int(tid), bbox_xyxy=[x1, y1, x2, y2], confidence=score,
                               bottom_center_xy=[(x1 + x2) / 2, y2]))
        self.stats.update(ticks=1, missing=int(missing), empty=int(not missing and not detections),
                          detections=len(detections), tracks=len(output))
        return dict(**event, frame_width=width, frame_height=height,
                    detection_count=None if missing else len(detections), tracks=output)


def infer(client, cameras, events, pool, codec, timing=None):
    available = [e for e in events if e["frame_status"] == "available"]
    if not available:
        return {}
    metadata = [{k: e[k] for k in ("camera_id", "frame_id", "timestamp")} for e in available]
    images = pool.map(lambda e: cameras[e["camera_id"]].image(e, codec), available)
    mime = "image/png" if codec == "png" else "image/jpeg"
    files = [("images", (f"frame.{codec}", data, mime)) for data in images]
    sent = perf_counter()
    response = client.post("/detect/batch", data={"metadata": json.dumps(metadata)}, files=files)
    if timing is not None:
        timing["http_ms"] = 1000 * (perf_counter() - sent)
    results = response.raise_for_status().json()
    mapped = {}
    # Check the entire response before changing any tracker state.
    for meta, data in zip(metadata, results, strict=True):
        result = FrameResult.model_validate(data)
        name = meta["camera_id"]
        if (any(getattr(result, k) != v for k, v in meta.items())
                or (result.width, result.height) != cameras[name].size):
            raise ValueError(f"API metadata mismatch for {name}")
        for d in result.detections:
            x1, y1, x2, y2 = d.xyxy
            if not (0 <= x1 < x2 <= result.width and 0 <= y1 < y2 <= result.height and 0 <= d.confidence <= 1):
                raise ValueError(f"Invalid detection for {name}")
        mapped[name] = result
    return mapped


def run(report, directory, url, codec, timeout, publish_events=False, trace=False, dashboard=False):
    cfg = load_yaml(SOURCES)
    sources = load_sources(cfg, report.get("cameras"))
    if report["site_id"] != cfg["site_id"] or len(sources) > MAX_BATCH:
        raise ValueError("Unexpected site or batch size")
    buffer = TickBuffer(sources, report["site_id"], report["session_id"], report["start_tick"], report["stop_tick"])
    directory.mkdir(parents=True, exist_ok=False)
    width = load_yaml(DEFAULT_CONFIG_PATH)["video"]["resize_width"]
    with ExitStack() as stack:
        client = stack.enter_context(httpx.Client(base_url=url, trust_env=False, timeout=30))
        health = client.get("/health").raise_for_status().json()
        live = None
        if dashboard:
            from streaming.live import LiveWindows
            if not publish_events or codec != "jpg" or health["model"] != "plaza-yolo26n-v7.pt":
                raise ValueError("Live dashboard requires GD3.4 events, JPEG and Plaza V7")
            live = LiveWindows(report, sources, directory)
        cameras = {}
        for name, src in sources.items():
            cameras[name] = Camera(src, width)
            stack.callback(cameras[name].close)
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=4))
        consumer = Consumer({"bootstrap.servers": broker(), "group.id": f"worker-{uuid4().hex}",
                             "enable.auto.commit": False, "auto.offset.reset": "error",
                             "queued.max.messages.kbytes": 8192})
        stack.callback(consumer.close)
        publisher = None
        if publish_events:
            from workers.camera_events import EventPublisher, build_counters

            sizes = {name: camera.size for name, camera in cameras.items()}
            buffers = {name: camera.tracker.max_frames_lost for name, camera in cameras.items()}
            publisher = EventPublisher(build_counters(sources, report, sizes, buffers))
        subscribe(consumer, report)
        stream = stack.enter_context((directory / "frames.jsonl").open("x", encoding="utf8"))
        print(f"READY {report['session_id']} {health}", flush=True)
        batches = Counter()
        durations = []
        begin = None
        receipts = [] if trace else None
        timings = []
        for events in consume_ticks(consumer, buffer, report, timeout, receipts):
            start = perf_counter()
            if begin is None:
                begin = start
            timing = {}
            results = infer(client, cameras, events, pool, codec, timing)
            inferred = perf_counter()
            batches[len(results)] += 1
            frames, records = [], []
            for event in events:
                name = event["camera_id"]
                frame = cameras[name].update(event, results.get(name))
                if publisher is not None:
                    emitted = publisher.update(frame)
                    if live:
                        frames.append(frame)
                        records.extend(emitted)
                stream.write(json.dumps(frame, separators=(",", ":"), allow_nan=False) + "\n")
            if live:
                live.update(frames, records, cameras)
            stream.flush()
            durations.append(1000 * (perf_counter() - start))
            if trace:
                timings.append(dict(tick=events[0]["tick"], done_ms=time_ns() // 1000000,
                                    service_ms=durations[-1], http_ms=timing.get("http_ms", 0),
                                    prepare_ms=1000 * (inferred - start) - timing.get("http_ms", 0)))
            if len(durations) % 100 == 0:
                print("Processed ticks:", len(durations), flush=True)
        deliveries = publisher.finish() if publisher is not None else None
        elapsed = perf_counter() - begin
    if trace:
        (directory / "timing.json").write_text(json.dumps(dict(receipts=receipts, ticks=timings)), encoding="utf8")
    summary = dict(session=report, model=health, codec=codec, tracker="bytetrack",
                   cameras={k: dict(v.stats) for k, v in cameras.items()}, partitions=buffer.partitions,
                   batches=dict(batches), duplicates=buffer.duplicates, elapsed_s=elapsed,
                   batch_processing_ms=dict(zip(("p50", "p95"), np.percentile(durations, [50, 95]).tolist())))
    if deliveries is not None:
        summary["analytics"] = deliveries
    (directory / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    print(directory, dict(batches), summary["batch_processing_ms"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--report", type=Path, help="Replay offsets from a producer delivery report")
    mode.add_argument("--live", metavar="SESSION", help="Start before a producer with this session ID")
    parser.add_argument("--start-tick", type=int, default=0)
    parser.add_argument("--ticks", type=int)
    parser.add_argument("--timeout", type=float, default=90)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--codec", choices=("jpg", "png"), default="jpg")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--trace", action="store_true", help="Record per-tick processing and Kafka timings")
    parser.add_argument("--dashboard", action="store_true", help="Compute GD4/GD5 for the live dashboard")
    parser.add_argument("--cameras", nargs="+", help="Live camera IDs, same selection as producer")
    parser.add_argument("--publish-events", action="store_true",
                        help="Send camera-metrics, zone-state and zone-crossings to Kafka")
    args = parser.parse_args()
    if args.report:
        if args.start_tick or args.ticks is not None or args.cameras:
            parser.error("Replay range comes from --report")
        report = json.loads(args.report.read_text(encoding="utf8"))
        if not report.get("offsets"):
            parser.error("Expected delivery report with offsets")
    else:
        cfg = load_yaml(SOURCES)
        stop = cfg["timeline"]["ticks"] if args.ticks is None else args.start_tick + args.ticks
        report = dict(topic=TOPIC, site_id=cfg["site_id"], session_id=args.live,
                      start_tick=args.start_tick, stop_tick=stop)
        if args.cameras:
            report["cameras"] = args.cameras
    run(report, args.out or REPO_ROOT / "artifacts/runs/gd3_3" / uuid4().hex, args.url, args.codec, args.timeout,
        args.publish_events, args.trace, args.dashboard)


if __name__ == "__main__":
    main()
