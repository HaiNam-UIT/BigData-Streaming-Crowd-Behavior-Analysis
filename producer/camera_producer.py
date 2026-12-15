"""Replay two cameras and run YOLO inference before publishing to Kafka."""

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
from itertools import groupby
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np
import torch
from confluent_kafka import KafkaException, Producer
from ultralytics import YOLO
from ultralytics.engine.results import Results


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
    args = parser.parse_args()
    if bool(args.cam01) != bool(args.cam03):
        parser.error("provide both camera video paths when overriding the defaults")
    if not args.model.is_file():
        parser.error(f"YOLO weights not found at {args.model}")
    if args.imgsz <= 0:
        parser.error("--imgsz must be positive")

    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    model = YOLO(str(args.model))
    if model.task != "detect":
        parser.error(f"{args.model.name} must be an object detection model")
    person_classes = [index for index, name in model.names.items() if name.casefold() == "person"]
    if not person_classes:
        parser.error(f"{args.model.name} has no 'person' class")
    paths = (args.cam01, args.cam03)
    if not args.cam01 and any(Path(path).is_file() for path in DEFAULT_VIDEOS):
        paths = DEFAULT_VIDEOS

    synthetic = not paths[0]
    cam03_offset = args.cam03_offset_ms if args.cam03_offset_ms is not None else (30 if synthetic else 0)
    offsets = (args.cam01_offset_ms, cam03_offset)
    if synthetic:
        sources = [synthetic_video(camera, offset) for camera, offset in zip(CAMERAS, offsets)]
    else:
        sources = [
            read_video(camera, path, offset)
            for camera, path, offset in zip(CAMERAS, paths, offsets)
        ]

    producer = Producer({
        "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9092"),
        "enable.idempotence": True,
        "message.timeout.ms": 10000,
    })
    site_id = os.getenv("SITE_ID", "PLAZA_01")
    session_id = uuid4().hex[:12]
    origin_ms = time.time_ns() // (SLOT_MS * 1_000_000) * SLOT_MS
    started_at = time.monotonic() - min(0, *offsets) / 1000
    source_type = "synthetic" if synthetic else "recorded"
    print(f"Streaming {source_type} video for {CAMERAS[0]} and {CAMERAS[1]} ({session_id})", flush=True)
    print(f"Running {args.model.name} on the edge producer CPU at image size {args.imgsz}", flush=True)

    def send(frame: Frame, result: Results | None) -> None:
        capture_ms = origin_ms + frame.relative_ms
        jpeg = None
        detections = None
        inference_ms = None
        if result is not None:
            boxes = result.boxes.cpu()
            detections = [
                {"bbox_xyxy": [round(value, 2) for value in bbox], "confidence": round(score, 4)}
                for bbox, score in zip(boxes.xyxy.tolist(), boxes.conf.tolist())
            ]
            inference_ms = round(result.speed["inference"], 1)
            ok, encoded = cv2.imencode(".jpg", result.plot(), [cv2.IMWRITE_JPEG_QUALITY, 75])
            if not ok:
                raise RuntimeError(f"JPEG encoding failed for {frame.camera_id} frame {frame.frame_id}")
            jpeg = base64.b64encode(encoded).decode("ascii")
        producer.produce(
            INPUT_TOPIC,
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
                "detector": args.model.name,
                "inference_ms": inference_ms,
                "detections": detections,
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
            results = model.predict(
                [frame.image for frame in frames],
                device="cpu", imgsz=args.imgsz, conf=0.30, iou=0.50,
                classes=person_classes, verbose=False,
            )
            for frame, result in zip(frames, results, strict=True):
                send(frame, result)
        # Advance both Kafka partitions beyond the last window on a finite replay.
        end_ms = last_relative_ms + 400
        time.sleep(max(0, started_at + end_ms / 1000 - time.monotonic()))
        for camera_id in CAMERAS:
            send(Frame(camera_id, -1, end_ms, None), None)
    except KeyboardInterrupt:
        pass
    finally:
        for source in sources:
            source.close()
        if producer.flush(10):
            raise RuntimeError("Kafka did not acknowledge every queued frame")


if __name__ == "__main__":
    main()
