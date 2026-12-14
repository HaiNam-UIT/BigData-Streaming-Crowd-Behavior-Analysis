import json
from types import SimpleNamespace

import pytest

from ai_service.config import load_yaml
from evaluation.check_camera_replay import cadence, read_offsets, verify
from producer import plaza_replay as replay


@pytest.fixture
def setup(monkeypatch):
    cfg = load_yaml(replay.SOURCES)
    monkeypatch.setattr(replay, "read_video_info", lambda path: {
        "source_fps": 10, "total_frames": 21000, "width": 1920, "height": 1080,
    })
    return cfg, replay.load_sources(cfg)


class FakeKafka:
    def __init__(self, error=None):
        self.error = error
        self.rows = []
        self.full = True

    def produce(self, topic, key, value, on_delivery):
        if self.full:
            self.full = False
            raise BufferError()
        assert topic == "camera-frames"
        self.rows.append((0, key, json.loads(value)))
        on_delivery(self.error, SimpleNamespace(offset=lambda: len(self.rows), partition=lambda: 0))

    def poll(self, timeout):
        pass

    def flush(self, timeout):
        return 0


def test_all_cameras_and_gap_round_trip(setup):
    cfg, sources = setup
    kafka = FakeKafka()
    report = replay.publish(cfg, sources, "demo", 8377, 8380, 0, kafka)
    assert report["delivered"] == len(kafka.rows) == 21
    assert report["offsets"] == {0: [1, 22]}
    result, probes = verify(kafka.rows, report, sources, True)
    assert result["available"] == 20
    assert result["missing"] == [dict(camera_id="CAM07", tick=8378,
                                      timestamp="1970-01-01T00:13:57.800000+00:00")]
    assert probes["CAM07"] == [8377, 8390]
    assert probes["CAM03"] == [8379, 8380, 8381]
    assert probes["CAM04"] == [8380, 8381, 8382]
    for _, key, row in kafka.rows:
        assert key == row["camera_id"].encode()
        if row["frame_status"] == "missing":
            assert row["frame_id"] is None and row["source_uri"] is None
        else:
            assert row["source_uri"].startswith("data/own_data/")
        assert "person_count" not in row


@pytest.mark.parametrize("fault", ["duplicate", "loss", "timestamp", "frame", "key", "partition"])
def test_checker_rejects_corruption(setup, fault):
    cfg, sources = setup
    kafka = FakeKafka()
    report = replay.publish(cfg, sources, "demo", 0, 3, 0, kafka)
    rows = kafka.rows
    p, key, row = rows[-1]
    if fault == "duplicate":
        rows.append(rows[-1])
    elif fault == "loss":
        rows.pop()
    elif fault == "timestamp":
        row["timestamp"] = "1970-01-01T00:00:01Z"
    elif fault == "frame":
        row["frame_id"] += 1
    elif fault == "key":
        rows[-1] = (p, b"CAM02", row)
    else:
        rows[-1] = (3, key, row)
    with pytest.raises(ValueError):
        verify(rows, report, sources)


def test_clock_uses_common_deadlines_not_per_camera(setup, monkeypatch):
    cfg, sources = setup
    now = [0.0]
    monkeypatch.setattr(replay, "perf_counter", lambda: now[0])
    monkeypatch.setattr(replay, "sleep", lambda delay: now.__setitem__(0, now[0] + delay))
    report = replay.publish(cfg, sources, "demo", 50, 61, 2, FakeKafka())
    assert report["elapsed_s"] == pytest.approx(.5)
    assert report["delivered"] == 77


@pytest.mark.parametrize("start,stop,speed", [(-1, 2, 1), (0, 20984, 1), (2, 2, 1),
                                               (0, 1, -1), (0, 1, float("nan"))])
def test_invalid_replay_before_sending(setup, start, stop, speed):
    cfg, sources = setup
    kafka = FakeKafka()
    with pytest.raises(ValueError):
        replay.publish(cfg, sources, "demo", start, stop, speed, kafka)
    assert not kafka.rows


def test_broker_failure_does_not_report_success(setup):
    cfg, sources = setup
    with pytest.raises(RuntimeError, match="delivery failed"):
        replay.publish(cfg, sources, "demo", 0, 1, 0, FakeKafka("offline"))


def test_source_preflight_rejects_short_video(setup, monkeypatch):
    cfg, _ = setup
    monkeypatch.setattr(replay, "read_video_info", lambda path: {
        "source_fps": 10, "total_frames": 20000, "width": 1920, "height": 1080,
    })
    with pytest.raises(ValueError, match="timeline"):
        replay.load_sources(cfg)


def test_cadence_handles_interleaved_partitions():
    result = cadence({9: [1201, 1200], 7: [1000, 1003], 8: [1099, 1100]})
    assert result == dict(ticks=3, elapsed_ms=200, interval_median_ms=100,
                          interval_min_ms=99, interval_max_ms=101, max_tick_span_ms=3)


def test_read_offsets_isolates_current_session_and_stops_at_exclusive_end():
    from collections import defaultdict
    from unittest.mock import Mock

    consumer = Mock()
    consumer.get_watermark_offsets.return_value = (5, 18)
    messages = []
    for offset, session in [(8, "current"), (9, "other"), (10, "current"), (11, "current")]:
        message = Mock()
        message.error.return_value = None
        message.partition.return_value = 0
        message.offset.return_value = offset
        message.key.return_value = b"CAM07"
        message.value.return_value = json.dumps(dict(tick=offset, site_id="P", session_id=session))
        message.timestamp.return_value = (1, 100 * offset)
        messages.append(message)
    consumer.consume.return_value = messages
    times = defaultdict(list)
    report = dict(topic="camera-frames", site_id="P", session_id="current", offsets={"0": [8, 11]})
    rows = list(read_offsets(consumer, report, times))
    assert [row["tick"] for _, _, row in rows] == [8, 10]
    assert times == {8: [800], 10: [1000]}
    consumer.get_watermark_offsets.return_value = (10, 18)
    with pytest.raises(ValueError, match="Unavailable offsets"):
        list(read_offsets(consumer, report, times))
