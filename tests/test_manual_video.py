import pytest

from evaluation import manual_alerts as alerts, manual_forecast as forecast
from evaluation.human_review import identify


def test_skip_missing_and_distinguish_zero():
    data = list(forecast.grid(["CAM07"], 17400))
    assert len(data) == 35 and data[0]["start_frame"] == 17411
    for item in data:
        item.update(density_spike="no", gathering="no", counterflow="no")
    predictions = [dict(camera_id="CAM07", isolated="True", split="test", status="scored",
                        start_tick=r["start_tick"], rule_active="False", flag="True") for r in data]
    data[0].update(density_spike="uncertain")
    data[1].update(gathering="uncertain", counterflow="yes")
    metrics, _ = alerts.compare(data, predictions)
    assert metrics[1]["tp"] == 1 and metrics[1]["fp"] == 33
    with pytest.raises(ValueError):
        alerts.compare(data[:-1], predictions)
    data[1]["counterflow"] = ""
    with pytest.raises(ValueError):
        alerts.compare(data, predictions)


@pytest.mark.parametrize("name", ["Dot-AI", "automated_model_review", "automated_model_proposal"])
def test_guard_review_metadata(name):
    with pytest.raises(ValueError):
        identify([dict(reviewer=name, date_yyyy_mm_dd="2026-01-01", guideline_version="1")])


def test_video_changes_match_integrated_headcount():
    assert forecast.person_ticks("0:2, 40:3, 85:1") == 230
    assert forecast.person_ticks("0:0, 99:1") == 1
    for entry in ("2:0", "0:3, 0:2", "0:1, 100:2", "0:-1"):
        with pytest.raises(ValueError):
            forecast.person_ticks(entry)


def test_forecast_exact_interval_and_both_directions():
    data = list(forecast.grid(["CAM01"]))
    for row in data:
        row.update(person_ticks=150, forward=1, reverse=2)
    predictions = []
    for target in ("flow_crossings", "mean_occupancy"):
        for m in (1, 3, 5):
            for t in range(17400, 20901-600*m, 100):
                v = 18*m if target == "flow_crossings" else 1.5
                predictions.append(dict(camera_id="CAM01", protocol="v7", split="test",
                    target=target, history_start_tick=t-600, target_start_tick=t,
                    target_stop_tick=t+600*m, minutes=m, **dict.fromkeys(forecast.METHODS, v)))
    scores, detail = forecast.compare(data, predictions)
    assert all(x["mae"] == 0 for x in scores)
    assert len(detail) == 54*2*len(forecast.METHODS)
    with pytest.raises(ValueError):
        forecast.compare(data+data[:1], predictions)
    with pytest.raises(ValueError):
        forecast.compare(data, predictions[:-1])
    data[1]["entry"] = "0:3"
    with pytest.raises(ValueError, match="Inconsistent entry"):
        forecast.compare(data, predictions)
    data[1]["person_ticks"] = ""
    with pytest.raises(ValueError):
        forecast.compare(data, predictions)
