"""Optional on-host V7 inference for aligned camera ticks, without an HTTP hop."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from time import perf_counter

import cv2
import numpy as np

from ai_service.config import DEFAULT_CONFIG_PATH, REPO_ROOT, load_yaml
from ai_service.detection_api import FrameResult, Person


def prefetched(ticks, cameras, pool):
    """One reader, one pending group. Never seek later frames during a preview."""
    iterator = iter(ticks)

    def prepare():
        events = next(iterator, None)
        if events is None:
            return None
        available = [e for e in events if e["frame_status"] == "available"]
        start = perf_counter()
        frames = list(pool.map(lambda e: cameras[e["camera_id"]].read(e), available))
        return events, (available, frames, (perf_counter() - start) * 1000)

    with ThreadPoolExecutor(max_workers=1) as reader:
        pending = reader.submit(prepare)
        while (batch := pending.result()) is not None:
            pending = reader.submit(prepare)
            yield batch


class LocalGPU:
    graph_batch = None
    _graph_shapes = None
    _retry_after = 0
    _graph_action = "dynamic"
    _RETRY_BATCHES = 100

    def __init__(self, sizes, imgsz=None):
        import torch
        from ultralytics import YOLO
        from workers.complete_nms import CompleteBatchPredictor

        cfg = load_yaml(DEFAULT_CONFIG_PATH)
        det = cfg["detection"]
        model = REPO_ROOT / cfg["paths"]["model_path"]
        if not model.is_file() or not torch.cuda.is_available():
            raise RuntimeError("Local GPU mode requires local weights and CUDA")
        torch.set_num_threads(1)
        cv2.setNumThreads(1)
        self.model = YOLO(str(model), task="detect")
        self.options = dict(predictor=CompleteBatchPredictor,
                            classes=[det["person_class_id"]], conf=det["conf_threshold"],
                            iou=det["iou_threshold"], imgsz=imgsz or det["imgsz"],
                            max_det=det["max_detections"], device="0", quantize=16,
                            verbose=False, rect=True)
        dummy = [np.zeros((h, w, 3), dtype=np.uint8) for w, h in sizes]
        for _ in range(3):
            self.model.predict(dummy, **self.options)
        torch.cuda.synchronize()
        if not self.model.predictor.model.fp16:
            raise RuntimeError("Expected FP16 inference")
        self.health = dict(model=model.name, device="cuda:0", imgsz=self.options["imgsz"],
                           status="ok", precision="fp16", transport="local-bgr",
                           complete_batch_nms=True, slow_batches=0)

        if os.environ.get("PLAZA_CUDA_GRAPH") == "1":
            from workers.graph_batch import GraphBatch
            self.graph_batch = GraphBatch(self.model.predictor, dummy)
            self._graph_shapes = self.graph_batch.shapes
            self.health.update(cuda_graph=True, cuda_graph_active=True, cuda_graph_fallback=False,
                               graph_interruptions=0, graph_recaptures=0, graph_capture_errors=0,
                               graph_replays=0, graph_dynamic_batches=0)
        # Black frames rarely exercise NMS. Prime both the actual replay path
        # and nonempty suppression before READY, outside all session counters.
        start = perf_counter()
        if self.graph_batch is not None:
            for result in self.graph_batch.predict(dummy):
                result.boxes.data.cpu()
        from workers.complete_nms import warmup_nms
        warmup_nms(self.model.predictor, dummy)
        torch.cuda.synchronize()
        self.health["extra_warmup_ms"] = round((perf_counter() - start) * 1000, 3)

    def _predict(self, frames):
        self._graph_action = "dynamic"
        if self.graph_batch is not None:
            if self.graph_batch.compatible(frames):
                results = self.graph_batch.predict(frames)
                self._graph_action = "replay"
                self.health["graph_replays"] = self.health.get("graph_replays", 0) + 1
                return results
            # YOLO may change its anchors on a different shape. Never reuse the
            # capture after a dynamic prediction or pad a missing camera.
            self.graph_batch = None
            self._graph_action = "interrupted"
            self.health.update(cuda_graph_active=False, cuda_graph_fallback=True,
                               graph_interruptions=self.health.get("graph_interruptions", 0) + 1)

        # A real, complete batch primes both the anchors and predictor.batch.
        # Return its predictions once, even when re-capture cannot be completed.
        results = self.model.predict(frames, **self.options)
        if self._graph_shapes is None:
            return results
        self.health["graph_dynamic_batches"] += 1
        if tuple(frame.shape for frame in frames) != self._graph_shapes:
            return results
        if self._retry_after:
            self._retry_after -= 1
            return results

        from workers.graph_batch import GraphBatch
        try:
            self.graph_batch = GraphBatch(self.model.predictor, frames)
        except (RuntimeError, ValueError) as error:
            # Limit expensive retries. Ordinary inference/replay errors propagate.
            self._retry_after = self._RETRY_BATCHES
            self._graph_action = "capture_failed"
            self.health["graph_capture_errors"] += 1
            self.health["graph_last_error"] = type(error).__name__
        else:
            self._graph_action = "recaptured"
            self.health["cuda_graph_active"] = True
            self.health["graph_recaptures"] += 1
        return results

    def infer(self, batch, cameras, timing, dashboard, previews=None):
        available, frames, timing["decode_ms"] = batch
        if not available:
            return {}
        start = perf_counter()
        results = self._predict(frames)
        if self._graph_shapes is not None:
            timing["graph_action"] = self._graph_action
            if self._graph_action not in ("replay", "dynamic"):
                print("CUDA graph", self._graph_action, "tick", available[0]["tick"],
                      "images", len(frames), flush=True)
        groups = {}
        for event, frame, result in zip(available, frames, results, strict=True):
            name = event["camera_id"]
            h, w = frame.shape[:2]
            if cameras[name].size != (w, h) or tuple(result.orig_shape) != (h, w):
                raise ValueError("Unexpected image dimensions")
            people = []
            for x, y, xx, yy, score, _ in result.boxes.data.cpu().tolist():
                if not (0 <= x < xx <= w and 0 <= y < yy <= h and 0 <= score <= 1):
                    raise ValueError(f"Invalid local detection for {name}")
                people.append(Person(xyxy=(x, y, xx, yy), confidence=score))
            groups[name] = FrameResult(camera_id=name, frame_id=event["frame_id"],
                                       timestamp=event["timestamp"], width=w, height=h,
                                       detections=people)
            # The next tick may already be decoding. Use this group's image only.
            if dashboard and event["tick"] % 100 == 99:
                ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
                if not ok:
                    raise OSError("Cannot encode dashboard preview")
                if previews is None:
                    cameras[name].latest = data.tobytes()
                else:
                    previews[name] = data.tobytes()
        timing["predict_ms"] = (perf_counter() - start) * 1000
        if timing["predict_ms"] > 2000 + 50 * len(frames):
            self.health["slow_batches"] += 1
            print("Slow prediction completed", available[0]["tick"], timing["predict_ms"], flush=True)
        return groups
