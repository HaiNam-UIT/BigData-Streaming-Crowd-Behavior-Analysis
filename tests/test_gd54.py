import numpy as np
import pandas as pd
import pytest

from streaming.anomaly_job import score
from evaluation.check_gd54 import starts
from evaluation.score_gd54 import evaluate
from training.train_gd54 import FEATURES, prepare, fit


def sample():
    return pd.DataFrame([dict(camera_id=c, zone_id="Z", start_tick=t, occupancy=i+1,
                              forward=2, reverse=1, valid_ticks=100, line_ticks=100, concentration=.3)
                         for c in ["CAM01", "CAM02"] for i, t in enumerate(range(0, 3600, 100))])


def build(data):
    return prepare(data, {"Z": 10}, {"train": [0, 1200], "val": [1200, 2400], "test": [2400, 3600]})


def test_history_is_causal_and_local():
    data = sample()
    expected = build(data)
    row = expected.query("start_tick == 600").iloc[0]
    assert row.delta == 3.5 and row.flow == 3 and row.opposition == pytest.approx(-1/3)
    data.loc[(data.camera_id == "CAM02") | (data.start_tick > 600), "occupancy"] = 400
    assert build(data).query("start_tick == 600").iloc[0].equals(row)
    assert expected.query("start_tick < 600").status.eq("warmup").all()


def test_gaps_partial_and_missing_ticks():
    data = sample()
    data.loc[data.start_tick == 600, "valid_ticks"] = 99
    data.loc[data.start_tick == 700, "line_ticks"] = 83
    rows = build(data[data.start_tick != 1600]).set_index("start_tick")
    assert rows.loc[600].status.eq("scored").all()
    assert rows.loc[700].status.eq("partial").all()
    assert rows.loc[1300].status.eq("warmup").all()
    assert rows.loc[1400].status.eq("scored").all()
    assert rows.loc[2200].status.eq("warmup").all()


def test_split_isolation_and_calibration():
    data = build(sample())
    assert data.query("start_tick in [1100,1200,1700,2300]").isolated.sum() == 0
    assert data.query("start_tick in [1000,1800,2200]").isolated.all()
    model, threshold = fit(data)
    test = data.split.eq("test")
    data.loc[test, "delta"] += 500
    other, threshold2 = fit(data)
    assert threshold == threshold2
    x = data.loc[test, FEATURES].to_numpy()
    np.testing.assert_array_equal(model.score_samples(x), other.score_samples(x))
    pred = score(data, model, FEATURES, threshold)
    assert pred.score.isna().equals(data.status.ne("scored"))
    assert pred.flag.equals(pred.score.gt(threshold))
    data.loc[test, "flow"] = np.nan
    with pytest.raises(ValueError, match="Non-finite"):
        score(data, model, FEATURES, threshold)


def test_duplicate_is_rejected():
    with pytest.raises(ValueError, match="Duplicate"):
        build(pd.concat([sample(), sample()]))


def test_merge_only_adjacent_flags_per_camera():
    data = pd.DataFrame(dict(camera_id=["a", "b", "a", "a", "a", "a"],
                             start_tick=[0, 0, 100, 300, 400, 500],
                             flag=[True, True, True, True, False, True]))
    assert starts(data.iloc[::-1]).sort_index().tolist() == [True, True, False, True, False, True]


def test_score_only_resolved_labels_and_half_open_intervals():
    template = pd.DataFrame([dict(sample_id="s", camera_id="a", start_tick=0, stop_tick=300)])
    review = template.assign(reviewer="review", density_spike="yes", gathering="no", counterflow="no")
    events = template.assign(event_type="DENSITY_SPIKE", reviewer="review", start_tick=100, stop_tick=200)
    df = pd.DataFrame(dict(camera_id="a", start_tick=[0, 100, 200], flag=[False, True, False],
                           rule_active=[True, True, False], isolated=True, split="test", status="scored"))
    results = evaluate(df, template, review, events)
    assert results["positive"] == 1 and results["forest"]["f1"] == 1
    assert results["rules"]["precision"] == .5
    with pytest.raises(ValueError, match="adjudicated"):
        evaluate(df, template, review.assign(gathering="uncertain"), events)
    with pytest.raises(ValueError, match="Inconsistent"):
        evaluate(df, template, review, events.iloc[:0])
    assert evaluate(df, template, review.assign(density_spike="no"), events.iloc[:0])["positive"] == 0
