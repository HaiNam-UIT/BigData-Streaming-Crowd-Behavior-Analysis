"""Person detection shared by the CLI and the inference service."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from ai_service.config import REPO_ROOT

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Detection:
    xyxy: tuple[float, float, float, float]
    confidence: float
    track_id: int | None = None


def resolve_device(device: str) -> str:
    if device and device.lower() != "auto":
        return device
    try:
        import torch
    except ImportError:
        return "cpu"
    return "0" if torch.cuda.is_available() else "cpu"


class PersonDetector:
    """Load YOLO once. By default use predict() for frames from any camera.

    Pass tracking_camera for a single ordered stream. Ultralytics persists tracker
    state on its model, so a tracking instance must never serve another stream.
    """

    def __init__(self, cfg: dict[str, Any], *, tracking_camera: str | None = None):
        from ultralytics import YOLO

        det = cfg.get("detection", {})
        self.model_name = str(det.get("model", "yolo11n.pt"))
        path = Path(cfg.get("paths", {}).get("model_path") or self.model_name)
        if not path.is_absolute():
            path = REPO_ROOT / path
        weights = str(path) if path.exists() else self.model_name
        self.device = resolve_device(str(det.get("device", "auto")))
        self.person_class_id = int(det.get("person_class_id", 0))
        self.conf = float(det.get("conf_threshold", 0.30))
        self.iou = float(det.get("iou_threshold", 0.50))
        self.imgsz = int(det.get("imgsz", 960))
        self.max_det = int(det.get("max_detections", 300))
        self._tracking_camera = tracking_camera
        self.tracker = None
        if tracking_camera is not None:
            self.tracker = str(cfg.get("tracking", {}).get("tracker", "bytetrack.yaml"))
        logger.info("Load model=%s device=%s", weights, self.device)
        self._model = YOLO(weights, task="detect")
        # TF32 convolution can shift detections across the confidence threshold
        # when batch size changes. Set this once per inference process.
        self.strict_fp32 = bool(det.get("strict_fp32", False)) and self.tracker is None
        if self.strict_fp32 and self.device != "cpu":
            import torch

            if hasattr(torch.backends.cudnn, "conv") and hasattr(torch.backends.cudnn.conv, "fp32_precision"):
                torch.backends.cudnn.conv.fp32_precision = "ieee"
            else:
                torch.backends.cudnn.allow_tf32 = False

    @property
    def model_device(self) -> str:
        """Read the backend in use. YOLO may keep its original weights on CPU."""
        if self._model.predictor is None:
            raise RuntimeError("Chưa chạy suy luận để xác định thiết bị")
        return str(self._model.predictor.device)

    def detect(self, frame: np.ndarray, *, camera_id: str) -> list[Detection]:
        """Return person boxes in the coordinates of a single BGR frame."""
        if not isinstance(frame, np.ndarray) or frame.ndim != 3 or frame.shape[2] != 3 or not frame.size:
            raise ValueError("Cần ảnh BGR có kích thước hợp lệ")
        if self.tracker is None:
            results = self._model.predict(source=frame, **self._options())
        else:
            if camera_id != self._tracking_camera:
                raise ValueError(f"Tracker chỉ dành cho {self._tracking_camera}, nhận {camera_id}")
            results = self._model.track(source=frame, **self._options(), persist=True, tracker=self.tracker)
        return self._detections(results[0]) if results else []

    def detect_batch(self, frames: list[np.ndarray]) -> list[list[Detection]]:
        """Batch equal shapes so YOLO's rectangular padding agrees with single-frame inference."""
        if self.tracker is not None:
            raise ValueError("Không dùng tracker cho batch nhiều camera")
        groups: dict[tuple[int, ...], list[int]] = {}
        for i, frame in enumerate(frames):
            if not isinstance(frame, np.ndarray) or frame.ndim != 3 or frame.shape[2] != 3 or not frame.size:
                raise ValueError(f"Ảnh BGR không hợp lệ ở vị trí {i}")
            groups.setdefault(frame.shape, []).append(i)

        output: list[list[Detection]] = [[] for _ in frames]
        for indices in groups.values():
            results = self._model.predict(source=[frames[i] for i in indices], **self._options())
            if len(results) != len(indices):
                raise RuntimeError("Số kết quả YOLO không khớp số ảnh")
            for i, result in zip(indices, results, strict=True):
                output[i] = self._detections(result)
        return output

    def _options(self) -> dict[str, Any]:
        return dict(
            classes=[self.person_class_id],
            conf=self.conf,
            iou=self.iou,
            imgsz=self.imgsz,
            max_det=self.max_det,
            device=self.device,
            verbose=False,
        )

    def _detections(self, result: Any) -> list[Detection]:
        boxes = result.boxes
        if boxes is None or not len(boxes):
            return []
        coords = boxes.xyxy.cpu().numpy()
        scores = boxes.conf.cpu().numpy()
        ids = boxes.id.cpu().numpy() if self.tracker is not None and boxes.id is not None else None
        return [
            Detection(
                xyxy=(float(x1), float(y1), float(x2), float(y2)),
                confidence=float(scores[i]),
                track_id=int(ids[i]) if ids is not None else None,
            )
            for i, (x1, y1, x2, y2) in enumerate(coords)
        ]
