"""Tests for the optional graph path, independent of CUDA or a trained model."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
import torch

from workers.gpu_batch import LocalGPU
from workers.graph_batch import GraphBatch


def worker():
    gpu = LocalGPU.__new__(LocalGPU)
    gpu.model = Mock()
    gpu.options = {"imgsz": 640}
    gpu.health = {}
    return gpu


def test_regular_path_is_the_default():
    gpu = worker()
    frames = [np.zeros((2, 4, 3), dtype=np.uint8)]
    assert gpu._predict(frames) is gpu.model.predict.return_value
    gpu.model.predict.assert_called_once_with(frames, imgsz=640)


def test_capture_retired_before_partial_batch():
    gpu = worker()
    frames = [np.zeros((2, 4, 3), dtype=np.uint8)] * 7
    graph = GraphBatch.__new__(GraphBatch)
    graph.shapes = tuple(x.shape for x in frames)
    graph.predict = Mock()
    gpu.graph_batch = graph
    assert gpu._predict(frames) is graph.predict.return_value
    assert not graph.compatible([np.zeros((3, 4, 3))] * 7)
    gpu._predict(frames[1:])
    assert gpu.graph_batch is None and gpu.health["cuda_graph_fallback"]
    gpu._predict(frames)
    graph.predict.assert_called_once_with(frames)
    assert gpu.model.predict.call_count == 2


def test_replay_refreshes_input_and_keeps_output_independent():
    graph = GraphBatch.__new__(GraphBatch)
    frames = [np.zeros((2, 4, 3), dtype=np.uint8)]
    graph.shapes = tuple(x.shape for x in frames)
    graph.input = torch.zeros(1)
    graph.output = torch.zeros(1)
    graph.batch = object()
    original = object()
    graph.graph = SimpleNamespace(replay=lambda:graph.output.copy_(graph.input))
    def postprocess(y, batch, originals):
        assert graph.predictor.batch is graph.batch and frames is originals
        return y
    graph.predictor = SimpleNamespace(batch=original, preprocess=Mock(side_effect=[
        torch.tensor([1.]),torch.tensor([2.]),torch.zeros(2),torch.zeros(1,dtype=torch.float16)
    ]), postprocess=postprocess)
    first, second = graph.predict(frames), graph.predict(frames)
    assert first.item() == 1 and second.item() == 2
    assert graph.predictor.batch is original
    for _ in range(2):
        with pytest.raises(ValueError, match="shape or precision"):
            graph.predict(frames)
    with pytest.raises(ValueError, match="Unexpected graph input"):
        graph.predict([])
