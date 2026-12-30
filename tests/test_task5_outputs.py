"""Round-trip model files and check that test performance never selects the policy."""
import lightgbm as lgb
import numpy as np
import pandas as pd
import pytest

from evaluation.task5_report import LABELS, policy


def test_selection_remains_based_on_validation():
    rows = []
    for i, method in enumerate(LABELS):
        for split in ("val","test"):
            rows.append(dict(protocol="v7",minutes=1,target="flow_crossings",method=method,split=split,
                             MAE=i+1 if split=="val" else len(LABELS)-i, RMSE=1, samples=210,
                             gain_vs_gru_pct=0, gain_vs_mean_60s_pct=0))
    scores = pd.DataFrame(rows)
    selected = policy(scores)[0]
    assert selected["selected"]=="last_10s"
    assert selected["test_mae"]==len(LABELS)
    scores.loc[scores.split=="test","MAE"] = -scores.loc[scores.split=="test","MAE"]+100
    assert policy(scores)[0]["selected"]==selected["selected"]
    with pytest.raises(ValueError):
        policy(scores.iloc[:-1])


def test_lightgbm_tree_byte_offsets(tmp_path):
    from evaluation.task5_forecast import fit_target
    from evaluation.task5_data import Batch, CAMERAS, TARGETS
    from evaluation.task5_models import lag_features

    rng = np.random.default_rng(363)
    def make(split,n):
        x = rng.random((n,6,5))
        y = x[:,-2:,:2].sum(1)
        return Batch(split, pd.DataFrame({"split":split, "camera_id":[CAMERAS[i%7] for i in range(n)]}), x, y)
    train,val = make("train",98),make("val",21)
    target = TARGETS[0]
    configs = {target:{"100":{cam:dict(order=[1,0,0],params=[1,.2,.5]) for cam in CAMERAS}}}
    params = fit_target(train,val,1,0,configs,np.ones(21),tmp_path)
    path = tmp_path/f"{target}.txt"
    assert b"\r\n" not in path.read_bytes()
    model = lgb.Booster(model_file=str(path))
    predicted = model.predict(lag_features(val.x,val.keys.camera_id),num_threads=1).clip(0)
    expected = params["validation"]["lightgbm"][params["lightgbm"]]["MAE"]
    np.testing.assert_allclose(abs(predicted-val.y[:,0]).mean(),expected)
