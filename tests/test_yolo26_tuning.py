from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import yaml

from evaluation.score_plaza_models import replay
from evaluation.tune_yolo26 import GRID, select
from spatial.plaza import ROOT


def test_selection_filters_before_minimising_mae():
    base = dict(split="calibration", name="default_50", mae=1.2, f1=.80, dense_mae=2.5, over=2)
    candidates = [base, dict(base, name="a", mae=1.0, f1=.79),
                  dict(base, name="b", mae=.99, dense_mae=2.6),
                  dict(base, name="c", mae=1.1), dict(base, name="d", mae=1.1, f1=.81)]
    assert select(candidates)["name"] == "d"
    assert select(candidates[:3]) == base
    with pytest.raises(ValueError):
        select([base, dict(base, split="test")])


def test_grid_is_distinct_and_thresholds_are_ordered():
    assert len(set((s.conf, s.iou, s.high, s.new, s.match, s.fuse) for s in GRID)) == len(GRID)
    assert all(.10 <= s.conf <= 1 and .10 < s.high <= s.new for s in GRID)
    assert GRID[0].tracker()["fuse_score"] is True


def test_split_replay_skips_unrelated_boxes(tmp_path):
    geo = yaml.safe_load((ROOT/"configs/geometry.yaml").read_text(encoding="utf8"))
    photos = pd.DataFrame(dict(frame_id=[200], zone_id=["Z_E"]))
    clips = pd.DataFrame(columns=["frame_id", "last_frame", "zone_id"])
    indices = np.r_[1, 2, 3, 164:201]
    # Three earlier frames with different box counts must not shift the selected offsets.
    sizes = np.r_[2, 1, 0, np.ones(37, int)]
    box = [440., 200., 500., 330., .7, 0.]
    boxes = np.tile(box, (sizes.sum(), 1)).astype("float32")
    boxes[:3, 4] = .1
    path = tmp_path/"sample.npz"
    np.savez(path, sizes=sizes, boxes=boxes, indices=indices, sha="test")
    args = (path, "CAM01", photos, clips, geo, SimpleNamespace(**GRID[0].tracker()))
    with pytest.raises(ValueError):
        replay(*args)
    pred, _, _, count = replay(*args, subset=True, confidence=.3)
    assert pred == {200: (1, 1)} and count == 37
    pred, _, _, _ = replay(*args, subset=True, confidence=.8)
    assert pred == {200: (0, 0)}
