"""Deterministic tests for Task 5 forecast inputs, fitting and combination."""
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from evaluation.task5_data import Batch, CAMERAS, validate
from evaluation.task5_forecast import metrics
from evaluation.task5_models import (
    BASE, METHODS, arima_fit, arima_one, arima_predict, choose, combine, errors,
    lag_features, moving, tune_weights,
)


def sample(split="val", tick=600):
    rows = pd.DataFrame(dict(camera_id=CAMERAS, split=split, history_start_tick=tick-600,
                             target_start_tick=tick, target_stop_tick=tick+600))
    x = np.tile(np.arange(6, dtype=float)[None, :, None], (7,1,5))
    return Batch(split, rows, x, np.ones((7,2)))


@pytest.mark.parametrize("minutes", [1,3,5])
def test_average_units_and_direction(minutes):
    x = sample().x
    x[:,:,1:3] = 100  # boundary crossings must not enter flow
    np.testing.assert_allclose(moving(x, minutes, 0)["mean_60s"], 2.5)
    np.testing.assert_allclose(moving(x, minutes, 1)["mean_60s"], 30*minutes)
    np.testing.assert_allclose(moving(x, minutes, 1)["mean_20s"], 54*minutes)


def test_lags_and_camera_flags():
    val = sample()
    data = lag_features(val.x, val.keys.camera_id)
    assert data.flow_lag1.eq(10).all() and data.flow_lag6.eq(0).all()
    assert data.occupancy_mean3.eq(4).all()
    np.testing.assert_array_equal(data[CAMERAS], np.eye(7))


@pytest.mark.parametrize("split", ["train","test"])
def test_no_selection_outside_validation(split):
    batch = sample(split)
    with pytest.raises(ValueError):
        choose(batch, 0, {})
    with pytest.raises(ValueError):
        tune_weights(batch, 1, {})
    with pytest.raises(ValueError):
        choose(replace(batch, split="val"), 0, {})


def test_enforce_minimum_weight_and_exact_mean():
    val = sample()
    predictions = {m:np.full(7,float(i==3)) for i,m in enumerate(BASE)}
    weights = tune_weights(val, 0, predictions)
    assert weights == dict(moving_average=.1,arima=.1,lightgbm=.1,gru=.7)
    result = combine(predictions, weights)
    np.testing.assert_allclose(result["ensemble"], .7)
    np.testing.assert_allclose(result["equal4"], .25)
    np.testing.assert_allclose(result["gru_lightgbm"], .5)
    with pytest.raises(ValueError):
        combine(predictions, dict(weights,gru=1.0))


def test_time_boundary_includes_entire_history():
    parts = dict(train=sample("train",600), val=sample("val",1800), test=sample("test",3000))
    validate(parts, 1)
    parts["test"] = sample("test",2900)
    with pytest.raises(ValueError, match="split"):
        validate(parts, 1)


@pytest.mark.parametrize("order,params", [([1,0,0],[1,.4,.5]),([1,0,1],[2,.6,-.2,.9]),([0,1,1],[-.5,1])])
def test_arima_matches_direct_filter_and_ignores_future(order, params):
    val = sample()
    val.x[:] = np.random.default_rng(363).uniform(0, 5, val.x.shape)
    cfg = {cam:dict(order=order,params=params) for cam in CAMERAS}
    pred = arima_predict(cfg, val, 3, 1)
    expected = [arima_one(cfg[cam], row[:,3]+row[:,4],18).clip(0).sum()
                for cam, row in zip(CAMERAS, val.x)]
    np.testing.assert_allclose(pred, expected, atol=1e-7)
    val.y[:] = 1e5
    np.testing.assert_allclose(arima_predict(cfg, val, 3, 1), expected, atol=1e-7)


def test_arima_cannot_fit_test_rows():
    with pytest.raises(ValueError, match="train"):
        arima_fit(sample("test").keys)


def test_evaluation_zero_baseline_safe():
    frame = sample().keys.assign(protocol="tmp", minutes=1,target="test", actual=0.,
                                 **dict.fromkeys(METHODS,0.))
    scores = metrics(frame)
    assert scores.MAE.eq(0).all() and scores.gain_vs_gru_pct.isna().all()
    with pytest.raises(ValueError):
        errors([0], [np.nan])
