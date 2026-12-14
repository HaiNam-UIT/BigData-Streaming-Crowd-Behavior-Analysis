from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import numpy as np
import pandas as pd
import pytest

from ai_service import app
from ai_service.detector import Detection, PersonDetector, resolve_device
from ai_service.preprocessing import FramePacket


class Boxes:
    def __init__(self, *rows, ids=None):
        # Emulate the small tensor interface used by the Ultralytics adapter.
        def tensor(values):
            return SimpleNamespace(cpu=lambda: SimpleNamespace(numpy=lambda: np.asarray(values)))

        self.xyxy = tensor([r[:4] for r in rows])
        self.conf = tensor([r[4] for r in rows])
        self.id = None if ids is None else tensor(ids)
        self.n = len(rows)

    def __len__(self):
        return self.n


@pytest.fixture
def yolo(monkeypatch):
    factory = Mock()
    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=factory))
    return factory


@pytest.fixture
def config(tmp_path):
    weights = tmp_path / "tiny.pt"
    weights.touch()
    return {
        "paths": {"model_path": str(weights)},
        "detection": {"device": "cpu", "model": "tiny.pt", "person_class_id": 3,
                      "conf_threshold": .4, "iou_threshold": .6, "imgsz": 512, "max_detections": 40},
        "tracking": {"tracker": "bytetrack.yaml", "enabled": True},
        "output": {"save_annotated_video": False},
    }


def test_stateless_detection_reuses_weights_and_preserves_boxes(yolo, config):
    frame = np.zeros((64, 96, 3), dtype=np.uint8)
    model = yolo.return_value
    model.predict.return_value = [
        SimpleNamespace(boxes=Boxes((1, 2, 5, 9, .85), (4, 3, 9, 8, .55)))
    ]
    detector = PersonDetector(config)
    for cam in ["CAM01", "CAM02"]:
        assert detector.detect(frame, camera_id=cam) == [
            Detection((1, 2, 5, 9), .85), Detection((4, 3, 9, 8), .55)
        ]
    yolo.assert_called_once_with(config["paths"]["model_path"], task="detect")
    assert model.predict.call_count == 2
    model.predict.assert_called_with(source=frame, classes=[3], conf=.4, iou=.6, imgsz=512,
                                     max_det=40, device="cpu", verbose=False)
    model.track.assert_not_called()


def test_model_device_uses_inference_backend_after_warmup(yolo, config):
    model = yolo.return_value
    model.device = "cpu"
    model.predictor = None
    detector = PersonDetector(config)
    with pytest.raises(RuntimeError):
        _ = detector.model_device
    model.predictor = SimpleNamespace(device="cuda:0")
    assert detector.model_device == "cuda:0"


def test_tracking_is_scoped_to_one_camera(yolo, config):
    frame = np.zeros((64, 96, 3), dtype=np.uint8)
    model = yolo.return_value
    model.track.side_effect = [
        [SimpleNamespace(boxes=Boxes((2, 4, 8, 10, .91), ids=[7]))],
        [SimpleNamespace(boxes=Boxes((2, 4, 8, 10, .90)))],
    ]
    detector = PersonDetector(config, tracking_camera="CAM01")
    assert detector.detect(frame, camera_id="CAM01") == [Detection((2, 4, 8, 10), .91, 7)]
    with pytest.raises(ValueError, match="CAM02"):
        detector.detect(frame, camera_id="CAM02")
    assert detector.detect(frame, camera_id="CAM01")[0].track_id is None
    assert model.track.call_count == 2
    assert model.track.call_args.kwargs["persist"] is True
    assert model.track.call_args.kwargs["tracker"] == "bytetrack.yaml"
    model.predict.assert_not_called()


def test_blank_and_malformed_inputs(yolo, config):
    detector = PersonDetector(config)
    model = yolo.return_value
    for bad in [None, np.empty((0, 5, 3)), np.zeros((8, 3)), np.zeros((10, 10, 4))]:
        with pytest.raises(ValueError, match="BGR"):
            detector.detect(bad, camera_id="CAM01")
    model.predict.assert_not_called()
    for empty in [[], [SimpleNamespace(boxes=None)], [SimpleNamespace(boxes=Boxes())]]:
        model.predict.return_value = empty
        assert detector.detect(np.zeros((8, 8, 3), dtype=np.uint8), camera_id="CAM01") == []


@pytest.mark.parametrize("available, expected", [(True, "0"), (False, "cpu")])
def test_auto_device(monkeypatch, available, expected):
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(
        cuda=SimpleNamespace(is_available=lambda: available)))
    assert resolve_device("auto") == expected
    assert resolve_device("cpu") == "cpu"
    assert resolve_device("1") == "1"


@pytest.mark.parametrize("tracking", [True, False])
def test_cli_metadata_and_empty_frame(tmp_path, monkeypatch, yolo, config, tracking):
    config["tracking"]["enabled"] = tracking
    model = yolo.return_value
    method = model.track if tracking else model.predict
    method.side_effect = [
        [SimpleNamespace(boxes=Boxes())],
        [SimpleNamespace(boxes=Boxes((11, 22, 41, 42, .88), ids=[9] if tracking else None))],
    ]
    frames = [FramePacket(np.zeros((60, 80, 3), np.uint8), i + 300, i,
                          datetime(2026, 1, 1, 0, 0, i, tzinfo=timezone.utc), 10)
              for i in range(2)]
    monkeypatch.setattr(app, "read_video_info", lambda _: {"source_fps": 10})
    monkeypatch.setattr(app, "iter_frames_auto", lambda *args, **kwargs: iter(frames))
    summary = app.run_inference("clip.mp4", "CAM03", "plaza", "s", "Z_NE", config, tmp_path)
    assert summary["stats"]["frames_read"] == 2
    assert summary["stats"]["frames_with_detections"] == 1
    assert summary["stats"]["total_detections"] == 1
    df = pd.read_csv(tmp_path / "tracking_results.csv")
    assert len(df) == 1
    row = df.iloc[0]
    assert (row.camera_id, row.frame_id, row.timestamp) == ("CAM03", 301, frames[1].timestamp.isoformat())
    assert (row.bottom_center_x, row.bottom_center_y, row.confidence) == (26, 42, .88)
    assert row.detector == "tiny"
    if tracking:
        assert (row.track_id, row.tracker) == (9, "bytetrack")
    else:
        assert pd.isna(row.track_id) and pd.isna(row.tracker)
