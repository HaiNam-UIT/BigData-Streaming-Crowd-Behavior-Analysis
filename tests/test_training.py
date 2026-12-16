import numpy as np
import pandas as pd
import pytest
import torch

from training.prepare_mot import box, SPLITS
from training.prepare_plaza import aggregate, ticks
from training.reid import retrieval, validate
from training.series import build_splits, FEATURES, errors


def test_mot_clipping_and_exclusive_sequences():
    assert box(1, 1, 100, 50, 100, 50) == (.5, .5, 1., 1.)
    assert box(-9, 1, 20, 10, 100, 50) == pytest.approx((.05, .1, .1, .2))
    assert box(101, 1, 20, 10, 100, 50) is None
    sequences = sum(SPLITS.values(), [])
    assert len(sequences) == len(set(sequences)) == 4


def test_cam07_timeline_gap():
    result = ticks(np.array([8377, 8378, 8389, 8390, 20994]),
                   [[0, 8378, 0], [8390, 20994, 11]], 20983)
    assert result.tolist() == [8377, -1, -1, 8379, -1]


def test_aggregate_counts_once_and_distinguishes_zero_from_missing():
    tracks = pd.DataFrame({"frame_id": [0, 0, 1], "track_id": [1, 1, 2],
                           "zone_id": ["A", "A", "B"]})
    events = pd.DataFrame({"frame_id": [1, 2, 4, 6], "camera_id": ["c"] * 4,
                           "direction": ["IN", "OUT", "REVERSE", "FORWARD"]})
    result = aggregate("c", 7, [[0, 2, 0], [3, 7, 0]], tracks, events, "A", 7, period=2)
    assert list(result.start_tick) == [0, 2, 4]
    assert result.iloc[0].occupancy == .5
    assert result.iloc[0].IN == 1
    assert result.iloc[1][FEATURES].isna().all()
    assert result.iloc[2].occupancy == 0
    assert result.iloc[2].REVERSE == 1
    assert result.iloc[2].FORWARD == 0


def test_forecast_has_no_future_or_cross_split_inputs():
    df = pd.DataFrame({"start_tick": np.arange(100)*100, "camera_id": "a",
                       "occupancy": np.arange(100), "IN": 99, "OUT": 88,
                       "FORWARD": 1, "REVERSE": 2})
    df.loc[20, "occupancy"] = np.nan
    splits = build_splits(df)
    for name, (start, end) in zip(["train", "val", "test"], [(0, 60), (60, 80), (80, 100)]):
        x, future, keys, _, _ = splits[name]
        for past, target, (_, tick) in zip(x, future, keys):
            i = tick // 100
            assert start <= i-6 and i+6 <= end
            assert 20 not in range(i-6, i+6)
            assert past[:, 0].tolist() == list(range(i-6, i))
            assert target.tolist() == [i+2.5, 18]


def test_errors():
    assert errors(np.array([0, 2]), np.zeros(2)) == pytest.approx({"MAE": 1, "RMSE": 2**.5})


def reid_rows():
    return pd.DataFrame([dict(image=f"{split}/{i}_{cam}.jpg", global_id=f"{split}{i}",
                              camera_id=cam, split=split,
                              role="train" if split == "train" else role)
                         for split in ["train", "val", "test"] for i in range(2)
                         for cam, role in [("a", "query"), ("b", "gallery")]])


def test_reid_requires_disjoint_ids_and_cross_camera_negatives():
    rows = reid_rows()
    validate(rows)
    with pytest.raises(ValueError, match="Identity overlap"):
        validate(rows.replace({"test0": "val0"}))
    rows.loc[rows.image == "test/1_b.jpg", "role"] = "query"
    with pytest.raises(ValueError, match="positives and negatives"):
        validate(rows)


def test_retrieval_rank_and_ap_ignore_same_camera():
    table = pd.DataFrame({"camera_id": ["a", "a", "b", "b"],
                          "global_id": ["1", "1", "2", "1"],
                          "role": ["query", "gallery", "gallery", "gallery"]})
    features = torch.tensor([[1., 0], [1., 0], [.9, .1], [.2, .8]])
    assert retrieval(table, features) == {"Rank1": 0., "Rank5": 1., "mAP": .5}
