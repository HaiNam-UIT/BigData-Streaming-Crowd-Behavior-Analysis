"""Simulate a scheduler pause after camera one, without sleeping or a GPU."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
import torch
from ultralytics.utils import nms

from workers.complete_nms import CompleteBatchPredictor


def test_deadline_does_not_drop_remaining_images(monkeypatch):
    raw = torch.zeros((7, 5, 8))
    raw[:, :, 0] = torch.tensor([30, 30, 10, 10, .9])
    raw[2, 4, 0] = 0  # a genuinely empty image stays empty
    predictor = CompleteBatchPredictor.__new__(CompleteBatchPredictor)
    predictor.args = SimpleNamespace(task="detect", conf=.3, iou=.5, classes=[0],
                                     agnostic_nms=False, max_det=300)
    predictor.model = SimpleNamespace(end2end=False)
    predictor.batch = ([str(i) for i in range(7)],)
    predictor.construct_results = lambda boxes, *_: boxes
    frames = [np.zeros((64, 64, 3), dtype=np.uint8)] * 7
    ref = nms.non_max_suppression(raw.clone(), .3, .5, [0])
    clock = Mock(side_effect=[0.] + [3.] * 10)
    monkeypatch.setattr(nms, "time", SimpleNamespace(time=clock))
    boxes = predictor.postprocess(raw.clone(), None, frames)
    assert [len(b) for b in boxes] == [1, 1, 0, 1, 1, 1, 1]
    for a, b in zip(boxes, ref, strict=True):
        torch.testing.assert_close(a, b)
    with pytest.raises(ValueError, match="Incomplete"):
        predictor.postprocess(raw[:1].clone(), None, frames)
