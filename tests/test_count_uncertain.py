import numpy as np
import pandas as pd
import pytest

from ai_service.config import load_yaml
from evaluation.replay_count_quality import POLICY, missing_tracks, replay
from evaluation.score_count_quality import score
from streaming.contracts import encode_event
from streaming.count_uncertain import AlertDisplay, CountQuality


@pytest.fixture
def cfg():
    return load_yaml(POLICY)


def stable(cfg, counts=(20, 20, 20)):
    state = CountQuality(cfg)
    for i, count in enumerate(counts):
        assert not state.update(i*100, count)["opened"]
    return state


def test_two_of_three_and_clear(cfg):
    st = stable(cfg)
    assert st.update(300, 14, lost=2)["status"] == "PENDING"
    assert not st.update(400, 12)["active"]
    hit = st.update(500, 12, peer_ticks=20)
    assert hit["opened"] and hit["reference"] == 20 and hit["delay_s"] == 20
    assert not st.update(600, 12, lost=2)["opened"]
    assert st.update(700, 12)["active"]
    assert st.update(800, 12)["closed"]
    assert st.update(900, 12, lost=2)["reference"] == 12


@pytest.mark.parametrize("count,lost,peer", [(12, 1, 19), (14.01, 4, 40), (20, 3, 0)])
def test_need_both_drop_and_support(cfg, count, lost, peer):
    assert not stable(cfg).update(300, count, lost=lost, peer_ticks=peer)["candidate"]


@pytest.mark.parametrize("counts", [(1, 1, 1), (2, 20, 2)])
def test_no_stable_reference(cfg, counts):
    assert stable(cfg, counts).update(300, 0, lost=2)["reference"] is None


def test_no_data_holds_active_and_restarts_clear(cfg):
    st = stable(cfg)
    assert st.update(300, 0, lost=2)["count"] == 0
    assert st.update(400, 12, lost=2)["opened"]
    assert st.update(500, 20)["active"]
    gap = st.update(600, 0, complete=False)
    assert gap["status"] == "NO_DATA" and gap["count"] is None and gap["active"]
    assert st.update(700, 20)["active"]
    assert st.update(800, 20)["closed"]


def test_gap_breaks_pending_vote_and_invalid_order_rejected(cfg):
    st = stable(cfg)
    st.update(300, 12, lost=2)
    assert not st.update(500, 12, lost=2)["candidate"]
    with pytest.raises(ValueError):
        st.update(500, 12)
    with pytest.raises(ValueError):
        st.update(600, float("nan"))


def test_preserve_other_alert_types():
    display = AlertDisplay()
    kind = "DENSITY_SPIKE"
    assert display.update([kind], True, True) == "COUNT_UNCERTAIN|DENSITY_SPIKE"
    assert display.update([], True, False) == kind
    assert display.update([], False, False) == kind
    assert display.update([], True, False) == kind
    assert display.update([], True, False) == ""


def test_track_ends_are_causal_and_check_whole_view(cfg):
    data = pd.DataFrame([(k, t, True) for k in range(3) for t in range(5)] + [(2, 14, False)],
                        columns=["track_id", "tick", "owned"])
    valid = np.ones(40, dtype=bool)
    lost = missing_tracks(data, valid, cfg)
    assert (lost[:14] == 0).all() and (lost[14:24] == 2).all() and not lost[24:].any()
    valid[9] = False
    assert not missing_tracks(data, valid, cfg).any()


def test_replay_uses_one_peer_per_window(cfg):
    windows = pd.DataFrame([("CAM01", "Z_E", i*100, n, True, "")
                            for i, n in enumerate([20, 20, 20, 12, 12])],
                           columns=["camera_id", "zone_id", "start_tick", "occupancy", "complete", "active"])
    signal = np.arange(500) % 100 < 15
    signals = {"CAM01": {"lost": np.zeros(500), "peers": {}},
               "CAM02": {"peers": {"CAM01": signal}}, "CAM03": {"peers": {"CAM01": signal}}}
    rows, events = replay(windows, signals, cfg)
    assert not rows.candidate.any() and not events
    signals["CAM02"]["peers"]["CAM01"] = np.arange(500) % 100 < 20
    rows, events = replay(windows, signals, cfg)
    assert len(events) == 1 and events[0]["evidence"]["emitted_tick"] == 500
    assert rows.iloc[-1].display_active == "COUNT_UNCERTAIN"
    encode_event("congestion-alerts", events[0])


def test_score_requires_review_and_excludes_missing_data():
    tasks = pd.DataFrame([(str(t), "CAM01", t, t+100) for t in range(0, 600, 100)],
                         columns=["sample_id", "camera_id", "start_tick", "stop_tick"])
    windows = tasks.assign(active=[True, True, False, False, True, True],
                           opened=[True, False, False, False, True, False],
                           status=["OBSERVED"]*5 + ["NO_DATA"], baseline_active="")
    labels = tasks.assign(reviewer="", occlusion="", undercount="", onset_tick="")
    assert score(tasks, labels, windows)["fp"] is None
    labels["reviewer"] = "test"
    labels["occlusion"] = ["yes", "no", "yes", "yes", "unsure", "no"]
    labels["undercount"] = ["yes", "no", "yes", "no", "yes", "no"]
    labels.loc[0, "onset_tick"] = "15"
    result = score(tasks, labels, windows)
    assert result["scored"] == 4 and result["tp_without_other_alerts"] == 1
    assert result["precision"] == result["recall"] == result["false_positive_rate"] == .5
    assert result["matched_delays_s"] == [8.5]
    with pytest.raises(ValueError):
        score(tasks, pd.concat([labels, labels]), windows)
