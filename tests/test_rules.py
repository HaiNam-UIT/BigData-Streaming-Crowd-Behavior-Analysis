"""GD5.3 replay and alert contracts."""
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from ai_service.config import load_yaml
from ai_service.preprocessing import ReplayTimeline
from evaluation.replay_alerts import RULES, event_counts, local_counts, review_rows
from spatial.plaza import ROOT
from streaming.contracts import encode_event
from streaming.rules import RuleState, Window, cluster_ticks


def state(area=25):
    clock = SimpleNamespace(fps=10, ticks=3000, epoch=datetime(1970, 1, 1, tzinfo=timezone.utc))
    return RuleState(load_yaml(RULES), clock, "site", "session", "CAM01", "Z_E", "flow", area)


def step(s, i, n=1, f=0, r=0, clusters=None):
    hits = s.update(i*100, Window(i*100, n, f, r, clusters or {}))
    for a in hits:
        assert encode_event("congestion-alerts", a)[0] == b"Z_E"
    return hits


def test_density_start_dedupe_reset_and_replay():
    def replay(area):
        s = state(area)
        for i in range(6):
            assert not step(s, i)
        first = step(s, 6, 3)
        assert not step(s, 7, 3)
        assert not step(s, 8)
        return first, step(s, 9, 4)
    first, next_event = replay(25)
    assert first[0]["alert_type"] == "DENSITY_SPIKE"
    assert first[0]["timestamp"] == "1970-01-01T00:01:10+00:00"
    assert first[0]["alert_id"] != next_event[0]["alert_id"]
    assert replay(25) == (first, next_event)
    assert replay(100) == ([], [])


@pytest.mark.parametrize("f,r,current_f,current_r,expected", [
    (1, 0, 0, 2, True), (0, 1, 2, 0, True), (1, 1, 0, 3, False),
    (1, 0, 2, 2, False), (1, 0, 0, 1, False), (0, 0, 0, 3, False)])
def test_counterflow_needs_dominant_history(f, r, current_f, current_r, expected):
    s = state()
    for i in range(6):
        assert not step(s, i, f=f, r=r)
    hits = step(s, 6, f=current_f, r=current_r)
    assert bool(hits) == expected
    if hits:
        assert hits[0]["alert_type"] == "POSSIBLE_COUNTERFLOW"
        assert hits[0]["evidence"]["line_id"] == "flow"


def test_same_disk_needs_three_people_at_seventy_distinct_ticks_in_each_bin():
    s = state()
    ticks = np.repeat(np.arange(70), 3)
    xy = np.tile([[-1., 0], [0., 0], [1., 0]], (70, 1))
    cfg = s.cfg["gathering"]
    assert not cluster_ticks(ticks[:-3], xy[:-3], cfg)
    assert not cluster_ticks(ticks[1::3], xy[1::3], cfg)
    centers = cluster_ticks(ticks, xy, cfg)
    assert centers[(0, 0)] == 70
    assert not step(s, 0, clusters={(9, 9): 99})
    assert not step(s, 1, clusters=centers)
    assert step(s, 2, clusters=centers)[0]["alert_type"] == "POSSIBLE_GATHERING"
    assert not step(s, 3, clusters=centers)


@pytest.mark.parametrize("explicit", [True, False])
def test_gap_restarts_every_rule(explicit):
    s = state()
    for i in range(6):
        step(s, i, f=2, clusters={(2, 3): 98})
    if explicit:
        assert not s.update(600, None)
    assert not step(s, 7, n=7, r=3, clusters={(2, 3): 98})
    assert not s.active
    with pytest.raises(ValueError):
        step(s, 7)
    with pytest.raises(ValueError):
        step(s, 8, n=float("nan"))


def test_confirmations_exclude_outage_and_boundary_lines():
    events = pd.DataFrame([("cam", 99, 101, "REVERSE"), ("cam", 99, 99, "IN"),
                           ("cam", 190, 301, "FORWARD"), ("cam", 201, 300, "REVERSE")],
                          columns=["camera_id", "tick", "confirmed_tick", "direction"])
    assert local_counts(events, {0: True, 100: True, 200: False, 300: True}) == {("cam", 100, "REVERSE"): 1}


def test_cam07_review_frames_skip_gap_and_cover_each_valid_bin_once():
    cfg = load_yaml(ROOT / "producer/video_sources.yaml")
    clock = ReplayTimeline.from_config(cfg["timeline"], "CAM07")
    valid = {t: t not in (8300, 20900) for t in range(0, 21000, 100)}
    tasks = list(review_rows("CAM07", "Z_SE", "cam7.mp4", clock, valid, 600))
    assert [i for r in tasks for i in range(r["start_tick"], r["stop_tick"], 100)] == [
        t for t in valid if valid[t]]
    first = next(r for r in tasks if r["start_tick"] == 8400)
    assert first["context_frame"] == first["start_frame"] == 8411
    assert first["stop_frame"] == 8711
    assert all(not r["reviewer"] and not r["gathering"] for r in tasks)


def test_event_time_watermark_and_incomplete_tail():
    clock = SimpleNamespace(ticks=250, source_frame=lambda t: t)
    events = pd.DataFrame([(99, 102), (96, 119), (97, 120), (100, 101), (201, 205)],
                          columns=["tick", "confirmed_tick"])
    events = events.assign(camera_id="cam", direction="REVERSE", track_id=events.index)
    counts, audit = event_counts(events, {"cam": clock}, 20)
    assert counts == {("cam", 0, "REVERSE"): 2, ("cam", 100, "REVERSE"): 1}
    assert audit.status.value_counts().to_dict() == {"accepted": 3, "late": 1, "unfinished": 1}


def test_spatial_and_local_flow_histories_are_independent():
    a, b = state(), state()
    for i in range(6):
        t = i*100
        a.update(t, Window(t, 1, 1, 0, {}, valid_ticks=70 if i == 2 else 100))
        b.update(t, Window(t, 1, 1, 0, {}, line_ticks=0 if i == 2 else 100))
    flow, = step(a, 6, n=6, r=2)
    density, = step(b, 6, n=6, r=2)
    assert flow["alert_type"] == "POSSIBLE_COUNTERFLOW"
    assert flow["evidence"]["window_end_tick"] == 700
    assert flow["evidence"]["emitted_tick"] == 720
    assert density["alert_type"] == "DENSITY_SPIKE"
    assert density["evidence"]["emitted_tick"] == 700


def test_no_repeat_when_a_single_frame_or_one_window_is_lost():
    s = state()
    c = {(4, 4): 90}
    assert not step(s, 0, clusters=c)
    original, = step(s, 1, clusters=c)
    assert not s.update(200, Window(200, 4, 0, 0, c, valid_ticks=99, line_ticks=99))
    assert not s.update(300, None)
    assert not step(s, 4, clusters=c)
    assert not step(s, 5, clusters=c)
    assert original["evidence"]["group_id"] in s.groups
    s.update(600, None)
    s.update(700, None)
    assert not step(s, 8, clusters=c)
    new, = step(s, 9, clusters=c)
    assert new["alert_id"] != original["alert_id"]


def test_separate_groups_can_start_together_and_change_grid_peak():
    s = state()
    c = {(3, 4): 95, (4, 4): 100, (4, 7): 90, (5, 4): 83}
    step(s, 0, clusters=c)
    alerts = step(s, 1, clusters=c)
    assert len({a["alert_id"] for a in alerts}) == 2
    assert not step(s, 2, clusters={(4, 4): 99, (5, 4): 100, (4, 7): 96})
    assert len(s.groups) == 2


def test_new_group_while_first_active_needs_own_persistence():
    s = state()
    first = {(1, 3): 98, (1, 4): 82}
    both = {**first, (5, 4): 90}
    step(s, 0, clusters=first)
    assert len(step(s, 1, clusters=first)) == 1
    assert not step(s, 2, clusters=both)
    new, = step(s, 3, clusters=both)
    assert new["evidence"]["center_m"] == [5, 4]
