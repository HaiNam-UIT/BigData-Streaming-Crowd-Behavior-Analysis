"""Replay two cameras and publish YOLO detections to Kafka."""

from __future__ import annotations

import argparse
import base64
import heapq
import json
import math
import os
import time
from collections.abc import Generator
from dataclasses import dataclass
from functools import lru_cache
from itertools import groupby
from pathlib import Path
from uuid import uuid4

import cv2
import httpx
import numpy as np
import torch
from confluent_kafka import KafkaException, Producer
from ultralytics.engine.results import Results

if __package__:
    from .ground_plane import GroundPlaneProjector, GroundRegion, InferenceRegion
    from .inference import RemoteDetector, YoloDetector
    from .kafka_config import kafka_connection
else:
    from ground_plane import GroundPlaneProjector, GroundRegion, InferenceRegion
    from inference import RemoteDetector, YoloDetector
    from kafka_config import kafka_connection


CAMERAS = ("CAM01", "CAM03")
DEFAULT_VIDEOS = ("data/raw/cam01.mp4", "data/raw/cam03.mp4")
SLOT_MS = 100
INPUT_TOPIC = "camera-demo-01-03-frames"


@dataclass
class Frame:
    camera_id: str
    frame_id: int
    relative_ms: int
    image: np.ndarray | None


def read_video(camera_id: str, path: str, offset_ms: int) -> Generator[Frame, None, None]:
    capture = cv2.VideoCapture(path)
    try:
        if not capture.isOpened():
            raise ValueError(f"{camera_id}: cannot open {path}")
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or fps <= 0:
            raise ValueError(f"{camera_id}: cannot read the frame rate of {path}")
        frame_id = 0
        first_pts = 0.0
        previous_ms = -1
        previous_slot = None
        while True:
            ok, image = capture.read()
            if not ok:
                if frame_id == 0:
                    raise ValueError(f"{camera_id}: no decodable frames in {path}")
                break
            pts_ms = capture.get(cv2.CAP_PROP_POS_MSEC)
            if frame_id == 0 and math.isfinite(pts_ms):
                first_pts = pts_ms
            elapsed_ms = pts_ms - first_pts
            if not math.isfinite(elapsed_ms) or elapsed_ms <= previous_ms:
                elapsed_ms = max(previous_ms + 1000 / fps, frame_id * 1000 / fps)
            previous_ms = elapsed_ms
            relative_ms = round(elapsed_ms) + offset_ms
            # Match the centered 100 ms Flink windows, with at most one frame per camera.
            slot = (relative_ms + SLOT_MS // 2) // SLOT_MS
            if slot != previous_slot:
                height, width = image.shape[:2]
                if width > 640:
                    size = (640, max(1, round(height * 640 / width)))
                    image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
                yield Frame(camera_id, frame_id, relative_ms, image)
                previous_slot = slot
            frame_id += 1
    finally:
        capture.release()


def synthetic_video(camera_id: str, offset_ms: int) -> Generator[Frame, None, None]:
    width, height = 640, 360
    floor = np.full((height, width, 3), (45, 52, 58), dtype=np.uint8)
    for x in range(0, width, 40):
        cv2.line(floor, (x, 0), (x, height), (65, 73, 80), 1)
    for y in range(0, height, 40):
        cv2.line(floor, (0, y), (width, y), (65, 73, 80), 1)
    cv2.rectangle(floor, (60, 70), (580, 290), (130, 142, 151), 2)
    perspective = cv2.getPerspectiveTransform(
        np.float32([[0, 0], [639, 0], [639, 359], [0, 359]]),
        np.float32([[125, 45], [598, 4], [633, 350], [0, 280]]),
    )
    frame_id = 0
    while True:
        image = floor.copy()
        seconds = (frame_id * SLOT_MS + offset_ms) / 1000
        for index, (speed, y, color) in enumerate([
            (68, 125, (104, 209, 248)), (43, 178, (209, 160, 113)), (55, 235, (141, 233, 148)),
        ]):
            x = 80 + round((seconds * speed + 160 * index) % 480)
            cv2.ellipse(image, (x + 4, y + 6), (14, 8), 20, 0, 360, (29, 35, 40), -1)
            cv2.circle(image, (x, y), 11, color, -1, cv2.LINE_AA)
            cv2.circle(image, (x, y - 9), 5, (230, 230, 230), -1, cv2.LINE_AA)
        if camera_id == "CAM03":
            image = cv2.warpPerspective(image, perspective, (width, height))
        yield Frame(camera_id, frame_id, frame_id * SLOT_MS + offset_ms, image)
        frame_id += 1


def delivery_report(error, message) -> None:
    if error is not None:
        raise KafkaException(error)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cam01", default=os.getenv("CAM01_VIDEO"), help="path to CAM01 video")
    parser.add_argument("--cam03", default=os.getenv("CAM03_VIDEO"), help="path to CAM03 video")
    parser.add_argument("--cam01-offset-ms", type=int, default=os.getenv("CAM01_OFFSET_MS", "0"))
    parser.add_argument("--cam03-offset-ms", type=int, default=os.getenv("CAM03_OFFSET_MS") or None)
    parser.add_argument("--model", type=Path, default=os.getenv("EDGE_MODEL_PATH", "artifacts/models/plaza-yolo26n-v7.pt"))
    parser.add_argument("--imgsz", type=int, default=os.getenv("EDGE_IMGSZ", "512"))
    parser.add_argument("--device", choices=("cpu", "mps"), default=os.getenv("EDGE_DEVICE", "cpu"))
    parser.add_argument("--inference-url", default=os.getenv("EDGE_INFERENCE_URL"))
    parser.add_argument(
        "--ground-plane", choices=("auto", "wildtrack", "off"),
        default=os.getenv("EDGE_GROUND_PLANE", "auto"),
        help="apply WILDTRACK calibration to the default recordings or opt in for alternate copies",
    )
    args = parser.parse_args()
    if bool(args.cam01) != bool(args.cam03):
        parser.error("provide both camera video paths when overriding the defaults")
    cv2.setNumThreads(1)
    try:
        detector = (
            RemoteDetector(args.inference_url) if args.inference_url
            else YoloDetector(args.model, args.device, args.imgsz)
        )
    except (httpx.HTTPError, KeyError, ValueError) as error:
        parser.error(str(error))
    paths = (args.cam01, args.cam03)
    if not args.cam01 and any(Path(path).is_file() for path in DEFAULT_VIDEOS):
        paths = DEFAULT_VIDEOS

    synthetic = not paths[0]
    use_calibration = not synthetic and (
        args.ground_plane == "wildtrack"
        or (args.ground_plane == "auto"
            and tuple(map(os.path.realpath, paths)) == tuple(map(os.path.realpath, DEFAULT_VIDEOS)))
    )
    projectors = (
        {camera: GroundPlaneProjector.for_camera(camera) for camera in CAMERAS}
        if use_calibration else {}
    )
    ground_area = GroundRegion.wildtrack() if use_calibration else None

    @lru_cache(maxsize=4)
    def inference_region(camera: str, width: int, height: int) -> InferenceRegion | None:
        if ground_area is None:
            return None
        return projectors[camera].inference_region(ground_area, width, height)

    def prepare(frame: Frame) -> tuple[np.ndarray, InferenceRegion | None]:
        height, width = frame.image.shape[:2]
        region = inference_region(frame.camera_id, width, height)
        return (frame.image if region is None else region.crop(frame.image)), region

    cam03_offset = args.cam03_offset_ms if args.cam03_offset_ms is not None else (30 if synthetic else 0)
    offsets = (args.cam01_offset_ms, cam03_offset)
    if synthetic:
        sources = [synthetic_video(camera, offset) for camera, offset in zip(CAMERAS, offsets)]
    else:
        sources = [
            read_video(camera, path, offset)
            for camera, path, offset in zip(CAMERAS, paths, offsets)
        ]

    topic = os.getenv("KAFKA_DETECTIONS_TOPIC", INPUT_TOPIC)
    kafka = kafka_connection(os.getenv("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9092"))
    delivery_timeout_seconds = 10
    producer_settings = {
        **kafka,
        "enable.idempotence": True,
    }
    if kafka["security.protocol"] == "SASL_SSL":
        delivery_timeout_seconds = 120
        producer_settings.update({
            "request.timeout.ms": 60_000,
            "message.max.bytes": 1_000_000,
        })
    producer_settings["message.timeout.ms"] = delivery_timeout_seconds * 1000
    producer = Producer(producer_settings)
    site_id = os.getenv("SITE_ID", "PLAZA_01")
    session_id = uuid4().hex[:12]
    origin_ms = time.time_ns() // (SLOT_MS * 1_000_000) * SLOT_MS
    started_at = time.monotonic() - min(0, *offsets) / 1000
    source_type = "synthetic" if synthetic else "recorded"
    print(f"Streaming {source_type} video for {CAMERAS[0]} and {CAMERAS[1]} ({session_id})", flush=True)
    inference_location = args.inference_url or f"{args.device.upper()} at image size {args.imgsz}"
    print(f"Running {detector.name} on {inference_location}", flush=True)
    if use_calibration:
        print("Running inference inside the shared WILDTRACK ground region", flush=True)

    def send(frame: Frame, result: Results | None, region: InferenceRegion | None = None) -> None:
        capture_ms = origin_ms + frame.relative_ms
        jpeg = None
        detections = None
        ground_points = None
        inference_ms = None
        if result is not None:
            if region is not None:
                height, width = frame.image.shape[:2]
                box_data = result.boxes.data.cpu().clone()
                box_data[:, [0, 2]] += region.x
                box_data[:, [1, 3]] += region.y
                ground_xy = projectors[frame.camera_id].project_boxes(
                    box_data[:, :4].numpy().astype(np.float64), width, height,
                )
                keep = ground_area.contains(ground_xy)
                ground_points = [
                    {"x_m": round(float(x), 3), "y_m": round(float(y), 3)}
                    for x, y in ground_xy[keep]
                ]
                result = Results(
                    region.draw_outline(frame.image), path=result.path, names=result.names,
                    boxes=box_data[torch.from_numpy(keep)], speed=result.speed,
                )
            boxes = result.boxes.cpu()
            box_xyxy = boxes.xyxy.numpy()
            detections = [
                {"bbox_xyxy": [round(value, 2) for value in bbox], "confidence": round(score, 4)}
                for bbox, score in zip(box_xyxy.tolist(), boxes.conf.tolist())
            ]
            inference_ms = round(result.speed["inference"], 1)
            ok, encoded = cv2.imencode(".jpg", result.plot(), [cv2.IMWRITE_JPEG_QUALITY, 75])
            if not ok:
                raise RuntimeError(f"JPEG encoding failed for {frame.camera_id} frame {frame.frame_id}")
            jpeg = base64.b64encode(encoded).decode("ascii")
        producer.produce(
            topic,
            key=f"{site_id}/{session_id}/{frame.camera_id}",
            partition=CAMERAS.index(frame.camera_id),
            timestamp=capture_ms,
            value=json.dumps({
                "site_id": site_id,
                "session_id": session_id,
                "camera_id": frame.camera_id,
                "frame_id": frame.frame_id,
                "capture_ms": capture_ms,
                "source_type": source_type,
                "detector": detector.name,
                "inference_ms": inference_ms,
                "detections": detections,
                "ground_points": ground_points,
                "jpeg_base64": jpeg,
            }),
            on_delivery=delivery_report,
        )
        producer.poll(0)

    last_relative_ms = 0
    try:
        replay = heapq.merge(*sources, key=lambda frame: frame.relative_ms)
        for _, slot in groupby(replay, key=lambda frame: (frame.relative_ms + SLOT_MS // 2) // SLOT_MS):
            frames = list(slot)
            last_relative_ms = frames[-1].relative_ms
            time.sleep(max(0, started_at + last_relative_ms / 1000 - time.monotonic()))
            images, regions = zip(*(prepare(frame) for frame in frames), strict=True)
            results = detector.predict(list(images))
            for frame, result, region in zip(frames, results, regions, strict=True):
                send(frame, result, region)
        # Advance both Kafka partitions beyond the last window on a finite replay.
        end_ms = last_relative_ms + 400
        time.sleep(max(0, started_at + end_ms / 1000 - time.monotonic()))
        for camera_id in CAMERAS:
            send(Frame(camera_id, -1, end_ms, None), None)
    except KeyboardInterrupt:
        pass
    finally:
        if isinstance(detector, RemoteDetector):
            detector.close()
        for source in sources:
            source.close()
        if producer.flush(delivery_timeout_seconds):
            raise RuntimeError("Kafka did not acknowledge every queued frame")


if __name__ == "__main__":
    main()
