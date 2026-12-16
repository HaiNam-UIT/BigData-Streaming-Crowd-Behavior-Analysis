"""Serve YOLO inference and the browser's live two-camera dashboard."""

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event
from typing import Annotated
from urllib.parse import urlsplit

import cv2
import numpy as np
from fastapi import FastAPI, File, HTTPException, Request, UploadFile, WebSocket
from fastapi.staticfiles import StaticFiles

from server.live import LatestPair, relay_pairs, stream_pairs


ROOT = Path(__file__).resolve().parents[1]
WEB_BUILD = ROOT / "web" / "dist"
MAX_IMAGE_BYTES = 2 * 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.detector = None
    if os.getenv("EDGE_INFERENCE_ENABLED", "true").lower() == "true":
        from producer.inference import YoloDetector

        cv2.setNumThreads(1)
        app.state.detector = YoloDetector(
            Path(os.getenv("EDGE_MODEL_PATH", str(ROOT / "artifacts/models/yolo11n.pt"))),
            os.getenv("EDGE_DEVICE", "cpu"),
            int(os.getenv("EDGE_IMGSZ", "512")),
        )
    app.state.latest = LatestPair()
    app.state.bounds = json.loads((ROOT / "configs/wildtrack_ground.json").read_text())
    stop = Event()
    relay = asyncio.create_task(asyncio.to_thread(
        relay_pairs, os.getenv("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9092"),
        app.state.latest, asyncio.get_running_loop(), stop,
    ))
    try:
        yield
    finally:
        stop.set()
        await relay


app = FastAPI(title="Plaza camera service", lifespan=lifespan)


def active_detector(request: Request):
    detector = request.app.state.detector
    if detector is None:
        raise HTTPException(503, "Inference is disabled for this service.")
    return detector


@app.get("/api/model")
def model_info(request: Request):
    detector = active_detector(request)
    return {
        "name": detector.name, "device": detector.device,
        "image_size": detector.image_size, "classes": detector.model.names,
    }


@app.get("/api/ground")
def ground_bounds(request: Request):
    return request.app.state.bounds


@app.post("/api/infer")
def infer(request: Request, frames: Annotated[list[UploadFile], File(min_length=1, max_length=2)]):
    if not same_origin(request):
        raise HTTPException(403, "Use the model service from its own origin.")
    detector = active_detector(request)
    images = []
    for frame in frames:
        data = frame.file.read(MAX_IMAGE_BYTES + 1)
        if len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(413, "Each frame must be at most 2 MB.")
        try:
            image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR) if data else None
        except cv2.error:
            image = None
        if image is None:
            raise HTTPException(422, "Each frame must be a decodable image.")
        if max(image.shape[:2]) > 1920:
            raise HTTPException(422, "Resize each frame to at most 1920 pixels on its longest edge.")
        images.append(image)
    results = detector.predict(images)
    return {"results": [
        {"boxes": result.boxes.data.cpu().tolist(), "inference_ms": result.speed["inference"]}
        for result in results
    ]}


def same_origin(connection: Request | WebSocket) -> bool:
    origin = connection.headers.get("origin")
    return not origin or urlsplit(origin).netloc == connection.headers.get("host")


@app.websocket("/ws/live")
async def live(socket: WebSocket):
    if not same_origin(socket):
        await socket.close(code=1008)
        return
    await socket.accept()
    await stream_pairs(socket, socket.app.state.latest)


if WEB_BUILD.is_dir():
    app.mount("/", StaticFiles(directory=WEB_BUILD, html=True), name="dashboard")
