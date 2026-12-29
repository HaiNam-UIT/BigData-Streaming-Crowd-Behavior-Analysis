"""Deterministic checks for the on-host worker. No GPU, DB or videos required."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from workers.gpu_batch import LocalGPU, prefetched


def event(t, cam="CAM01", missing=False):
    return dict(camera_id=cam, tick=t, frame_id=None if missing else t,
                timestamp="1970-01-01T00:00:00Z",
                frame_status="missing" if missing else "available")


def fake_gpu(*boxes):
    model = LocalGPU.__new__(LocalGPU)

    def predict(frames):
        return [SimpleNamespace(orig_shape=frame.shape[:2],
                                boxes=SimpleNamespace(data=SimpleNamespace(cpu=lambda: np.array(boxes))))
                for frame in frames]

    model.model = SimpleNamespace(predict=predict)
    model.options = {}
    return model


def test_prefetch_only_one_group_and_preview_uses_correct_tick():
    seen = []
    ready = Event()

    def read(row):
        seen.append(row["tick"])
        if row["tick"] == 100:
            ready.set()
        return np.full((8, 12, 3), row["tick"], np.uint8)

    cameras = {"CAM01": SimpleNamespace(read=read, size=(12, 8))}
    with ThreadPoolExecutor(2) as pool:
        stream = prefetched(([event(t)] for t in range(99, 104)), cameras, pool)
        events, first = next(stream)
        assert ready.wait(3)
        assert seen == [99, 100]
        result = fake_gpu([1, 2, 6, 7, .9, 0]).infer(first, cameras, {}, True)
        assert result["CAM01"].frame_id == events[0]["tick"]
        preview = cv2.imdecode(np.frombuffer(cameras["CAM01"].latest, np.uint8), cv2.IMREAD_COLOR)
        assert np.all(preview == 99)
        assert [group[0]["tick"] for group, _ in stream] == list(range(100, 104))


def test_mixed_and_empty_batches_skip_missing_without_reordering():
    frame = np.zeros((8, 12, 3), np.uint8)
    cams = {name: SimpleNamespace(read=lambda _: frame, size=(12, 8)) for name in ["CAM01", "CAM02"]}
    ticks = [[event(t, name, t == 0 or name == "CAM01") for name in cams] for t in range(2)]
    with ThreadPoolExecutor(2) as pool:
        batches = list(prefetched(ticks, cams, pool))
    gpu = fake_gpu()
    assert gpu.infer(batches[0][1], cams, {}, False) == {}
    result = gpu.infer(batches[1][1], cams, {}, False)
    assert list(result) == ["CAM02"] and not result["CAM02"].detections


def test_decoder_error_reaches_caller():
    def bad_read(row):
        raise OSError("bad video")

    with ThreadPoolExecutor(1) as pool, pytest.raises(OSError, match="bad video"):
        list(prefetched([[event(0)]], {"CAM01": SimpleNamespace(read=bad_read)}, pool))


def test_bad_box_cannot_reach_tracker():
    gpu = fake_gpu([1, 2, 60, 7, .9, 0])
    batch = ([event(0)], [np.zeros((8, 12, 3), np.uint8)], 0.)
    with pytest.raises(ValueError, match="Invalid local detection"):
        gpu.infer(batch, {"CAM01": SimpleNamespace(size=(12, 8))}, {}, False)

def test_isolated_preview_waits_for_previous_tracker():
    cams = {"CAM01": SimpleNamespace(size=(12, 8), latest=b"previous")}
    previews = {}
    batch = ([event(99)], [np.zeros((8, 12, 3), np.uint8)], 0.)
    fake_gpu().infer(batch, cams, {}, True, previews)
    assert cams["CAM01"].latest == b"previous"
    assert previews["CAM01"].startswith(b"\xff\xd8")


def test_capture_seek_is_not_a_read():
    from unittest.mock import Mock
    from workers.inference_worker import Camera

    camera = Camera.__new__(Camera)
    camera.capture = Mock()
    camera.capture.get.return_value = 0.0
    camera.seek(1200)
    camera.capture.set.assert_called_once_with(cv2.CAP_PROP_POS_FRAMES, 1200)
    camera.capture.read.assert_not_called()
