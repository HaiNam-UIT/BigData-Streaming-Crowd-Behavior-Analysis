"""CPU tests for graph re-capture after changes to an aligned camera batch."""
from __future__ import annotations

from unittest.mock import Mock

import numpy as np
import pytest

from workers.gpu_batch import LocalGPU
from workers.graph_batch import GraphBatch


@pytest.fixture
def recovery(monkeypatch):
    gpu = LocalGPU.__new__(LocalGPU)
    frames = [np.full((8, 12, 3), i, np.uint8) for i in range(7)]
    gpu.options = {"imgsz": 640}
    gpu.health = dict(cuda_graph=True, cuda_graph_active=True, graph_dynamic_batches=0,
                      graph_recaptures=0, graph_capture_errors=0, graph_replays=0)
    gpu.model = Mock()
    gpu.model.predict.side_effect = lambda images, **_: [id(f) for f in images]
    gpu._graph_shapes = tuple(f.shape for f in frames)
    def build(predictor, images):
        assert predictor is gpu.model.predictor
        assert tuple(f.shape for f in images) == gpu._graph_shapes
        graph = GraphBatch.__new__(GraphBatch)
        graph.shapes = gpu._graph_shapes
        graph.predict = Mock(side_effect=lambda fs: [id(f) for f in fs])
        return graph
    gpu.graph_batch = build(gpu.model.predictor, frames)
    create = Mock(side_effect=build)
    monkeypatch.setattr("workers.graph_batch.GraphBatch", create)
    return gpu, frames, create


def test_multiple_gaps_and_no_padding(recovery):
    gpu, frames, create = recovery
    first = gpu.graph_batch
    partial = frames[:3] + frames[4:]
    for group, action in [(frames, "replay"), (partial, "interrupted"), (partial, "dynamic"),
                          (frames, "recaptured"), (frames, "replay"), (frames[1:], "interrupted"),
                          (frames, "recaptured"), (frames, "replay")]:
        assert gpu._predict(group) == list(map(id, group))
        assert gpu._graph_action == action
    first.predict.assert_called_once()
    assert create.call_count == 2
    assert gpu.health["graph_interruptions"] == gpu.health["graph_recaptures"] == 2
    assert gpu.health["graph_replays"] == 3
    assert gpu.health["graph_dynamic_batches"] == gpu.model.predict.call_count == 5
    assert gpu.health["cuda_graph_active"] and gpu.health["cuda_graph_fallback"]


def test_all_missing_and_mismatched_camera_sizes(recovery):
    gpu, frames, create = recovery
    assert gpu.infer(([], [], 0.), {}, {}, False) == {}
    gpu.model.predict.assert_not_called()
    mismatched = frames[:-1] + [np.zeros((4, 12, 3), np.uint8)]
    gpu._predict(mismatched)
    gpu._predict(mismatched)
    assert gpu.graph_batch is None and not gpu.health["cuda_graph_active"]
    create.assert_not_called()
    gpu._predict(frames)
    create.assert_called_once_with(gpu.model.predictor, frames)
    assert gpu.health["cuda_graph_active"]


def test_capture_error_keeps_predictions_and_backs_off(recovery):
    gpu, frames, create = recovery
    gpu._RETRY_BATCHES = 2
    build = create.side_effect
    create.side_effect = RuntimeError("capture failed")
    gpu._predict(frames[:-1])
    assert gpu._predict(frames) == list(map(id, frames))
    assert gpu._graph_action == "capture_failed" and gpu.graph_batch is None
    assert gpu.health["graph_capture_errors"] == 1
    create.side_effect = build
    for group in [frames, frames[:-1], frames]:
        gpu._predict(group)
        assert gpu.graph_batch is None
    gpu._predict(frames)
    assert gpu._graph_action == "recaptured" and create.call_count == 2
    gpu._predict(frames)
    assert gpu._graph_action == "replay"


def test_prediction_errors_propagate(recovery):
    gpu, frames, create = recovery
    gpu.model.predict.side_effect = ValueError("bad input")
    with pytest.raises(ValueError, match="bad input"):
        gpu._predict(frames[1:])
    create.assert_not_called()
