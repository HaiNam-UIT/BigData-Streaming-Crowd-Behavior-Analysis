"""GD3.3: consume aligned camera references, call FastAPI and track locally."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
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
from producer.plaza_replay import SOURCES, TOPIC, broker, session_sources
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

    def seek(self, frame_id):
        # Only open the validated local source, never a URI supplied by Kafka.
        if self.capture is None:
            self.capture = cv2.VideoCapture(str(REPO_ROOT / self.source.uri), cv2.CAP_FFMPEG,
                                            [cv2.CAP_PROP_N_THREADS, 1])
        cap = self.capture
        if round(cap.get(cv2.CAP_PROP_POS_FRAMES)) != frame_id:
            if not cap.set(cv2.CAP_PROP_POS_FRAMES, frame_id):
                raise OSError(f"Seek failed: {self.source.camera_id}/{frame_id}")
        return cap

    def read(self, event):
        frame_id = event["frame_id"]
        cap = self.seek(frame_id)
        ok, frame = cap.read()
        if not ok or round(cap.get(cv2.CAP_PROP_POS_FRAMES)) != frame_id + 1:
            raise OSError(f"Decode failed: {self.source.camera_id}/{frame_id}")
        return cv2.resize(frame, self.size, interpolation=cv2.INTER_AREA)

    def image(self, event, codec):
        resized = self.read(event)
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


def counter_for_session(counter, dashboard, sources, publish_events, gpu_imgsz):
    if counter is None:
        counter = ("H" if "CAM07" in sources else "E") if dashboard else "legacy"
    if counter not in ("legacy", "E", "H"):
        raise ValueError("Unknown line counter")
    if counter != "legacy" and not publish_events:
        raise ValueError(f"Use --publish-events with counter {counter}")
    if counter == "H" and ("CAM07" not in sources or gpu_imgsz not in (None, 640)):
        raise ValueError("Plaza H requires CAM07 and --gpu-imgsz 640. Use --counter E for other sizes.")
    return counter


def run(report, directory, url, codec, timeout, publish_events=False, trace=False, dashboard=False, *,
        local_gpu=False, overlap=False, gpu_imgsz=None, preseek=False, counter=None):
    cfg = load_yaml(SOURCES)
    sources = session_sources(cfg, report)
    counter = counter_for_session(counter, dashboard, sources, publish_events, gpu_imgsz)
    if counter == "H":
        # Match the 640 FP16 benchmark, including decoding the original BGR frames.
        local_gpu, gpu_imgsz, overlap = True, 640, True
    if not local_gpu and (overlap or preseek or gpu_imgsz is not None):
        raise ValueError("Use --local-gpu for local decoder and GPU options")
    if report["site_id"] != cfg["site_id"] or len(sources) > MAX_BATCH:
        raise ValueError("Unexpected site or batch size")
    buffer = TickBuffer(sources, report["site_id"], report["session_id"], report["start_tick"], report["stop_tick"])
    directory.mkdir(parents=True, exist_ok=False)
    width = load_yaml(DEFAULT_CONFIG_PATH)["video"]["resize_width"]
    with ExitStack() as stack:
        if counter == "H" and "PLAZA_CUDA_GRAPH" not in os.environ:
            os.environ["PLAZA_CUDA_GRAPH"] = "1"
            stack.callback(os.environ.pop, "PLAZA_CUDA_GRAPH", None)
        gpu = None
        if local_gpu:
            from workers.gpu_batch import LocalGPU, prefetched
            sizes = [(width, round(src.height * width / src.width)) for src in sources.values()]
            gpu = LocalGPU(sizes, gpu_imgsz)
            health = gpu.health
        else:
            client = stack.enter_context(httpx.Client(base_url=url, trust_env=False, timeout=30))
            health = client.get("/health").raise_for_status().json()
        live = None
        if dashboard:
            from streaming.live import LiveWindows
            if not publish_events or codec != "jpg" or health["model"] != "plaza-yolo26n-v7.pt":
                raise ValueError("Live dashboard requires GD3.4 events, JPEG and Plaza V7")
            live = LiveWindows(report, sources, directory)
            if counter == "H":
                from workers.plaza_e import MAX_LAG
                if live.delay <= MAX_LAG:
                    raise ValueError("Dashboard closes before H can confirm a crossing")
            (directory / "profile.json").write_text(json.dumps(dict(
                session=report["session_id"], counter=counter, imgsz=health.get("imgsz"),
                local_gpu=local_gpu)), encoding="utf8")
        cameras = {}
        for name, src in sources.items():
            cameras[name] = Camera(src, width)
            stack.callback(cameras[name].close)
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=4))
        consumer = Consumer({"bootstrap.servers": broker(), "group.id": f"worker-{uuid4().hex}",
                             "enable.auto.commit": False, "auto.offset.reset": "error",
                             "queued.max.messages.kbytes": 8192})
        stack.callback(consumer.close)
        publisher = detail = None
        if publish_events:
            from workers.camera_events import EventPublisher, build_counters

            sizes = {name: camera.size for name, camera in cameras.items()}
            buffers = {name: camera.tracker.max_frames_lost for name, camera in cameras.items()}
            counters = build_counters(sources, report, sizes, buffers, counter=counter)
            if counter == "H":
                detail = counters["CAM07"].plaza_h
            publisher = EventPublisher(counters)
        seek_ms = 0
        if overlap or preseek:
            # Position local video decoders before announcing readiness. No prediction
            # or update is allowed until consume_ticks validates the Kafka messages.
            started = perf_counter()
            positions = [(cam, cam.source.clock.source_frame(report["start_tick"])) for cam in cameras.values()]
            list(pool.map(lambda pair: pair[0].seek(pair[1]), (p for p in positions if p[1] is not None)))
            seek_ms = 1000 * (perf_counter() - started)
        subscribe(consumer, report)
        stream = stack.enter_context((directory / "frames.jsonl").open("x", encoding="utf8"))
        print(f"READY {report['session_id']} {health} counter={counter}", flush=True)
        batches = Counter()
        durations = []
        begin = None
        receipts = [] if trace else None
        timings = []
        ticks = consume_ticks(consumer, buffer, report, timeout, receipts)
        if gpu:
            # Close the prefetch thread before closing Kafka or any camera.
            batches_in = prefetched(ticks, cameras, pool)
            stack.callback(batches_in.close)
        else:
            batches_in = ((events, None) for events in ticks)

        def finish_tick(events, results, start, inferred, timing, view):
            # Only one thread ever updates the trackers, event stream and live windows.
            post_start = perf_counter()
            batches[len(results)] += 1
            frames, records = [], []
            for event in events:
                name = event["camera_id"]
                frame = cameras[name].update(event, results.get(name))
                if publisher is not None:
                    emitted = (publisher.update(frame, view=view) if name == "CAM07" and detail
                               else publisher.update(frame))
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
                if gpu:
                    timings[-1].update(timing, prepare_ms=timing["decode_ms"],
                                       post_ms=1000 * (perf_counter() - post_start))
            if len(durations) % 100 == 0:
                print("Processed ticks:", len(durations), flush=True)

        writer = stack.enter_context(ThreadPoolExecutor(1)) if overlap else None
        pending = None
        for events, batch in batches_in:
            start = perf_counter()
            if begin is None:
                begin = start - (batch[2] / 1000 if gpu else 0)
            timing = {}
            view = None
            previews = {} if writer else None
            if gpu:
                results = gpu.infer(batch, cameras, timing, dashboard, previews)
                if detail:
                    detail_start = perf_counter()
                    view = detail.prepare(events[0]["tick"], batch)
                    timing["detail_ms"] = 1000 * (perf_counter() - detail_start)
            else:
                results = infer(client, cameras, events, pool, codec, timing)
            inferred = perf_counter()
            if writer:
                # At most one earlier tick in flight. Propagate its errors before
                # handing off this tick, with no queue of uncommitted frames.
                if pending is not None:
                    pending.result()
                for name, image in previews.items():
                    cameras[name].latest = image
                pending = writer.submit(finish_tick, events, results, start, inferred, timing, view)
            else:
                finish_tick(events, results, start, inferred, timing, view)
        if pending is not None:
            pending.result()
        deliveries = publisher.finish() if publisher is not None else None
        elapsed = perf_counter() - begin
    if trace:
        (directory / "timing.json").write_text(json.dumps(dict(receipts=receipts, ticks=timings)), encoding="utf8")
    summary = dict(session=report, model=health, codec="raw" if gpu else codec, tracker="bytetrack",
                   cameras={k: dict(v.stats) for k, v in cameras.items()}, partitions=buffer.partitions,
                   batches=dict(batches), duplicates=buffer.duplicates, elapsed_s=elapsed,
                   batch_processing_ms=dict(zip(("p50", "p95"), np.percentile(durations, [50, 95]).tolist())))
    if gpu:
        summary.update(overlap=overlap, seek_before_ready_ms=seek_ms)
    if deliveries is not None:
        summary["analytics"] = deliveries
        summary["counter"] = counter
        if detail:
            summary["cam07_detail"] = detail.summary()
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
    parser.add_argument("--preseek", action="store_true", help="Position local decoders before the source starts")
    parser.add_argument("--overlap", action="store_true", help="Position video first and track during the next prediction")
    parser.add_argument("--gpu-imgsz", type=int, choices=(640, 768, 960))
    parser.add_argument("--local-gpu", action="store_true", help="Use on-host FP16 YOLO and prefetch one tick")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--codec", choices=("jpg", "png"), default="jpg")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--trace", action="store_true", help="Record per-tick processing and Kafka timings")
    parser.add_argument("--dashboard", action="store_true", help="Compute GD4/GD5 for the live dashboard")
    parser.add_argument("--counter", choices=("H", "E", "legacy"),
                        help="Dashboard defaults to H (local GPU 640) with CAM07, E without CAM07. "
                             "Other runs default to legacy.")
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
        args.publish_events, args.trace, args.dashboard, local_gpu=args.local_gpu,
        overlap=args.overlap, gpu_imgsz=args.gpu_imgsz, preseek=args.preseek, counter=args.counter)


if __name__ == "__main__":
    main()
