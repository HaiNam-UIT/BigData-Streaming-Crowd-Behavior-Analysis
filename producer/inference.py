"""Run the edge detector locally or call the FastAPI model service."""

from pathlib import Path
from threading import Lock

import cv2
import httpx
import numpy as np
import torch
from ultralytics import YOLO
from ultralytics.engine.results import Results


class YoloDetector:
    def __init__(self, weights: Path, device: str, image_size: int) -> None:
        if not weights.is_file():
            raise ValueError(f"YOLO weights not found at {weights}")
        if image_size <= 0:
            raise ValueError("Model image size must be positive")
        if device not in ("cpu", "mps"):
            raise ValueError("Model device must be cpu or mps")
        if device == "mps" and not torch.backends.mps.is_available():
            raise ValueError("MPS is unavailable in this runtime. Run the model natively on macOS.")

        torch.set_num_threads(2)
        self.model = YOLO(str(weights))
        if self.model.task != "detect":
            raise ValueError(f"{weights.name} must be an object detection model")
        self.person_classes = [index for index, name in self.model.names.items() if name.casefold() == "person"]
        if not self.person_classes:
            raise ValueError(f"{weights.name} has no 'person' class")
        self.name = weights.name
        self.device = device
        self.image_size = image_size
        self.lock = Lock()

    def predict(self, images: list[np.ndarray]) -> list[Results]:
        with self.lock:
            return self.model.predict(
                images, device=self.device, imgsz=self.image_size, conf=0.30, iou=0.50,
                classes=self.person_classes, verbose=False,
            )


class RemoteDetector:
    def __init__(self, url: str) -> None:
        self.client = httpx.Client(base_url=url, timeout=15, trust_env=False)
        try:
            response = self.client.get("/api/model")
            response.raise_for_status()
            model = response.json()
            self.name = model["name"]
            self.names = {int(index): name for index, name in model["classes"].items()}
        except (httpx.HTTPError, KeyError, ValueError):
            self.client.close()
            raise

    def predict(self, images: list[np.ndarray]) -> list[Results]:
        files = []
        for image in images:
            ok, data = cv2.imencode(".png", image, [cv2.IMWRITE_PNG_COMPRESSION, 0])
            if not ok:
                raise RuntimeError("Model input could not be encoded")
            files.append(("frames", ("frame.png", data.tobytes(), "image/png")))
        response = self.client.post("/api/infer", files=files)
        response.raise_for_status()
        return [
            Results(
                image, path="frame.png", names=self.names,
                boxes=torch.tensor(prediction["boxes"], dtype=torch.float32).reshape(-1, 6),
                speed={"inference": prediction["inference_ms"]},
            )
            for image, prediction in zip(images, response.json()["results"], strict=True)
        ]

    def close(self) -> None:
        self.client.close()
