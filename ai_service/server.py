"""Run with python -m uvicorn ai_service.server:app --host 127.0.0.1 --port 8000."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path
from threading import Lock

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel

from ai_service.config import DEFAULT_CONFIG_PATH, REPO_ROOT, load_yaml
from ai_service.detection_api import router
from ai_service.detector import PersonDetector
from ai_service.metrics import DetectionTiming, Metrics

logger = logging.getLogger("uvicorn.error")


class Health(BaseModel):
    status: str
    model: str
    device: str
    imgsz: int


def load_detector(config_path: Path) -> PersonDetector:
    cfg = load_yaml(config_path)
    det = cfg.setdefault("detection", {})
    device = os.getenv("YOLO_DEVICE", str(det.get("device", "auto"))).strip().lower()
    if device == "cuda":
        device = "0"
    elif device.startswith("cuda:") and device[5:].isdecimal():
        device = device[5:]
    if device not in {"auto", "cpu"} and not device.isdecimal():
        raise ValueError("YOLO_DEVICE cần là auto, cpu, cuda hoặc chỉ số GPU")
    det["device"] = device

    # Never silently switch to a different checkpoint or download during startup.
    paths = cfg.setdefault("paths", {})
    weights = Path(paths.get("model_path") or det.get("model", "yolo11n.pt"))
    if not weights.is_absolute():
        weights = REPO_ROOT / weights
    if not weights.is_file():
        raise FileNotFoundError(f"Thiếu trọng số YOLO tại {weights}")
    paths["model_path"] = str(weights)
    det["model"] = weights.name
    return PersonDetector(cfg)


def create_app(config_path: Path = DEFAULT_CONFIG_PATH) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        detector = load_detector(config_path)
        # Ultralytics selects its inference backend lazily on the first predict().
        detector.detect(np.zeros((540, 960, 3), dtype=np.uint8), camera_id="warmup")
        health = Health(status="ok", model=detector.model_name,
                        device=detector.model_device, imgsz=detector.imgsz)
        logger.info("YOLO ready: model=%s, device=%s", health.model, health.device)
        app.state.decode_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="decode")
        app.state.inference_lock = Lock()
        app.state.detector = detector
        app.state.health = health
        try:
            yield
        finally:
            app.state.decode_pool.shutdown(wait=True)
            app.state.health = None
            app.state.detector = None

    api = FastAPI(title="SE363 · Plaza AI", lifespan=lifespan)
    api.state.metrics = Metrics()
    api.add_middleware(DetectionTiming)
    api.include_router(router)

    @api.get("/metrics")
    def metrics(request: Request) -> dict:
        """Thống kê theo worker cho POST /detect và /detect/batch."""
        return request.app.state.metrics.snapshot()

    @api.get("/health", responses={503: {"description": "Detector chưa sẵn sàng"}})
    async def health(request: Request) -> Health:
        """Trả về thiết bị và mô hình đã chạy thành công khi khởi động."""
        state = request.app.state
        if getattr(state, "health", None) is None or state.detector is None:
            raise HTTPException(status_code=503, detail="Detector chưa sẵn sàng")
        return state.health

    return api


app = create_app()
