from datetime import datetime, timezone

import pytest

from ai_service.preprocessing import ReplayTimeline
from evaluation.check_gd63 import compare
from producer.plaza_replay import Source, frame_event, session_sources, with_gap


def source():
    clock = ReplayTimeline(datetime(1970, 1, 1, tzinfo=timezone.utc), 10, 20,
                           ((0, 8, 0), (20, 31, 11)))
    return Source("CAM07", "Z_SE", "plaza.mp4", clock, 1920, 1080)


def test_gap_preserves_native_missing_tick_and_offset():
    src = source()
    view = with_gap(src, 11, 14)
    assert src.clock.source_frame(12) == 23
    assert [view.clock.source_frame(t) for t in range(7, 15)] == [7, None, 20, 21, None, None, None, 25]
    row = frame_event(view, 13, "PLAZA_01", "gd63-test")
    assert row["frame_status"] == "missing" and row["source_uri"] is None and row["frame_id"] is None
    assert frame_event(view, 14, "PLAZA_01", "gd63-test")["frame_id"] == 25


def test_isolated_outage(monkeypatch):
    monkeypatch.setattr("producer.plaza_replay.load_sources", lambda cfg, cameras: {"CAM07": source()})
    report = dict(session_id="gd63-abc", test_gap=["CAM07", 6, 11], start_tick=0, stop_tick=20)
    assert session_sources({}, report)["CAM07"].clock.segments == ((0, 6, 0), (22, 31, 11))
    for override in (dict(session_id="normal"), dict(test_gap=["CAM07", 6, 20]),
                     dict(test_gap=["CAM02", 1, 3]), dict(test_gap=["CAM07", 8, 2])):
        with pytest.raises(ValueError):
            session_sources({}, {**report, **override})


def test_recovery_page_is_html():
    from fastapi.testclient import TestClient
    from dashboard.recovery import app

    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert 'id="seek"' in response.text


def test_replaced_record_cannot_hide_behind_matching_totals():
    expected = [(1200, "CAM01"), (1200, "CAM02")]
    assert compare(expected, expected[::-1]) == dict(missing=0, extra=0, duplicates=0)
    assert compare(expected, [expected[0]]*2) == dict(missing=1, extra=1, duplicates=1)
