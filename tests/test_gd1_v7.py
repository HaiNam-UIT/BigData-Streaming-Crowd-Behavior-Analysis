import json
import numpy as np
import pandas as pd
import pytest

from evaluation import benchmark_gd1_v7 as paired


def test_per_clip_keeps_zero_and_counts_each_direction():
    clips = pd.DataFrame(dict(file=["a", "b"], tick=[10, 10000], camera_id=["CAM01"]*2,
                              split=["calibration", "test"]))
    matches = pd.DataFrame(dict(file=["a"]*4, line_type=["flow", "boundary", "boundary", "flow"],
                                result=["TP", "FP", "TP", "FN"]))
    data = paired.clip_metrics(matches, clips, "m")
    assert len(data) == 6
    assert data.loc[data.file == "b", "f1"].isna().all()
    assert data.loc[data.file == "b", "predicted"].sum() == 0
    assert data.iloc[0].reference == data.iloc[0].predicted == 3
    assert data.iloc[0].f1 == pytest.approx(2/3)
    assert data.iloc[1].fp == data.iloc[2].fn == 1
    with pytest.raises(ValueError):
        paired.clip_metrics(matches.assign(file="unknown"), clips, "m")


def test_accept_only_identical_frames_and_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(paired, "weights", lambda name: tmp_path / name / "model.pt")
    for model in paired.V7_MODELS:
        root = tmp_path / model
        root.mkdir()
        checkpoint = root / "model.pt"
        checkpoint.write_bytes(model.encode())
        meta = dict(name=model, options=paired.OPTIONS, gpu="gpu", end2end=False, torch="torch",
                    ultralytics="version", sha256=paired.digest(checkpoint))
        (root / "model.json").write_text(json.dumps(meta))
        for cam in paired.CAMERAS:
            np.savez(root / (cam+".npz"), sha=cam, indices=np.arange(3012 if cam == "CAM02" else 3048))
    assert len(paired.check_inputs(tmp_path)) == 7
    np.savez(root / "CAM01.npz", sha="different", indices=np.arange(3048))
    with pytest.raises(ValueError, match="Different source"):
        paired.check_inputs(tmp_path)
    (root / "model.json").write_text(json.dumps(dict(meta, torch="changed")))
    with pytest.raises(ValueError, match="settings"):
        paired.check_inputs(tmp_path)
    checkpoint.write_bytes(b"changed")
    with pytest.raises(ValueError, match="weights"):
        paired.check_inputs(tmp_path)
