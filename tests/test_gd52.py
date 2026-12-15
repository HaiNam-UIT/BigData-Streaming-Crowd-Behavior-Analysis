"""GD5.2 forecast units, chronology, metric and selection invariants."""
import numpy as np
import pandas as pd
import pytest

from evaluation.forecast_baselines import METHODS, choose, forecast, samples, scores


@pytest.mark.parametrize("minutes", [1, 3, 5])
def test_zone_uses_average_people_not_person_bins(minutes):
    x = np.full((2, 6, 3), 99.)
    x[0, :, 0] = np.arange(6)
    x[1, :, 0] = 0
    predictions = forecast(x, "zones", minutes)
    np.testing.assert_allclose(predictions["last_10s"], [5, 0])
    np.testing.assert_allclose(predictions["mean_60s"], [2.5, 0])
    expected = pd.Series(np.arange(6)).ewm(span=6, adjust=True).mean().iloc[-1]
    np.testing.assert_allclose(predictions["ewma_60s"], [expected, 0])


@pytest.mark.parametrize("minutes", [1, 3, 5])
def test_flow_sums_yellow_directions_per_horizon(minutes):
    x = np.full((1, 6, 4), 100.)
    x[0, :, 2] = 1
    x[0, :, 3] = [1, 1, 1, 1, 1, 4]
    predictions = forecast(x, "lines", minutes)
    assert predictions["last_10s"].item() == 30 * minutes
    assert predictions["mean_60s"].item() == 15 * minutes
    assert 15 * minutes < predictions["ewma_60s"].item() < 30 * minutes


def test_pooled_validation_mae_then_rmse_only():
    val = pd.DataFrame(dict(split=["val", "val"], actual=[0, 2], last_10s=[0, 4],
                            mean_60s=[1, 3], ewma_60s=[2, 4]))
    assert scores(val)["last_10s"] == {"MAE": 1, "RMSE": np.sqrt(2)}
    assert choose(val) == "mean_60s"
    assert choose(val.assign(last_10s=[0, 2])) == "last_10s"
    with pytest.raises(ValueError, match="validation"):
        choose(val.assign(split=["val", "test"]))


def test_no_filling_gaps_or_using_wrong_horizon():
    for x in (np.zeros((1, 5, 3)), np.full((1, 6, 3), np.nan), np.full((1, 6, 3), -1)):
        with pytest.raises(ValueError):
            forecast(x, "zones", 1)
    with pytest.raises(ValueError):
        forecast(np.zeros((1, 6, 3)), "zones", 0)


def test_predictions_ignore_future_and_scaled_inputs(tmp_path):
    table = pd.DataFrame(dict(split=["val"], camera_id=["CAM01"], zone_id=["Z_E"],
                              history_start_tick=[12600], target_start_tick=[13200],
                              target_stop_tick=[13800]))
    for target in (0, 1000):
        table.assign(mean_occupancy=target).to_csv(tmp_path / "zones_1m_val.csv", index=False)
        np.savez(tmp_path / "zones_1m_val.npz", features=["occupancy", "peak", "density_m2"],
                 target="mean_occupancy", camera_id=["CAM01"], target_start_tick=[13200],
                 X=np.ones((1, 6, 3)), X_scaled=np.full((1, 6, 3), -5),
                 y=[target], future=np.full((1, 6), target))
        result = samples(tmp_path, "zones", 1, "val", {"CAM01": "Z_E"})
        np.testing.assert_allclose(result[list(METHODS)], 1)
        assert result.actual.item() == target
    with pytest.raises(ValueError, match="location"):
        samples(tmp_path, "zones", 1, "val", {"CAM01": "Z_N"})
