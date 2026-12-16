import json
from hashlib import sha256

import numpy as np
import pytest

from training.compare_plaza import summarize
from training.plaza_finetune import validate_snapshot


def test_fixed_threshold_does_not_truncate_ap_curve():
    # One low-confidence TP is retained for AP but excluded at the operating point.
    items = [
        dict(gt=2, scores=np.array([.9, .2]), count=1, tp=np.ones((2, 10), bool)),
        dict(gt=1, scores=np.array([.4, .3]), count=2, tp=np.zeros((2, 10), bool)),
    ]
    result = summarize(items)
    assert result["tp"] == 1 and result["fp"] == result["fn"] == 2
    assert result["f1"] == pytest.approx(1/3)
    assert result["MAE"] == result["RMSE"] == 1 and result["bias"] == 0
    assert result["AP50_95"] > 1/3


def test_no_person_predictions():
    result = summarize([dict(gt=3, count=0, scores=np.array([]), tp=np.empty((0, 10), bool))])
    assert result["MAE"] == 3
    assert result["AP50"] == result["f1"] == result["precision"] == 0


def test_snapshot_detects_changes_and_leaks(tmp_path):
    (tmp_path / "data.yaml").write_text("names: [person]\ntrain: images/train\nval: images/val\ntest: images/test\n")
    items = {}
    for split, n, offset in [("train", 28, 0), ("val", 6, 200), ("test", 6, 400)]:
        for folder in ("images", "labels"):
            (tmp_path / folder / split).mkdir(parents=True)
        for cam in range(1, 8):
            for i in range(n):
                key = f"CAM{cam:02d}_{offset+i}"
                image = f"images/{split}/{key}.jpg"
                label = f"labels/{split}/{key}.txt"
                for name in (image, label):
                    (tmp_path / name).write_bytes(key.encode())
                h = sha256(key.encode()).hexdigest()
                items[key] = dict(file=image, label=label, split=split, sha256=h, label_sha256=h,
                                  tick=offset+i, camera=key.split("_")[0])
    lock = tmp_path / "lock.json"
    lock.write_text(json.dumps(dict(items=items)))
    validate_snapshot(tmp_path)
    (tmp_path / label).write_bytes(b"modified")
    with pytest.raises(ValueError, match=label):
        validate_snapshot(tmp_path)
    (tmp_path / label).write_bytes(key.encode())
    items[key]["tick"] = 0
    lock.write_text(json.dumps(dict(items=items)))
    with pytest.raises(ValueError, match="temporal"):
        validate_snapshot(tmp_path)
    (tmp_path / "data.yaml").write_text("train: images/test")
    with pytest.raises(ValueError, match="dataset paths"):
        validate_snapshot(tmp_path)
