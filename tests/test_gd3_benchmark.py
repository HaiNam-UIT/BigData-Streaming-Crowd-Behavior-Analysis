import json

import pytest

from ai_service.config import load_yaml
from evaluation.report_gd3 import check_matrix, distribution, output_timings, queue
from producer import plaza_replay
from workers.camera_events import build_counters


@pytest.fixture
def config(monkeypatch):
    monkeypatch.setattr(plaza_replay, "read_video_info", lambda _: {
        "source_fps": 10, "total_frames": 21000, "width": 1920, "height": 1080})
    return load_yaml(plaza_replay.SOURCES)


@pytest.mark.parametrize("names", [[], ["CAM02", "CAM02"], ["CAM08"]])
def test_reject_invalid_subset(config, names):
    with pytest.raises(ValueError, match="distinct"):
        plaza_replay.load_sources(config, names)


@pytest.mark.parametrize("count", [1, 3, 7])
def test_only_selected_cameras_open_and_count(config, count):
    names = [f"CAM{i:02d}" for i in range(1, count + 1)]
    sources = plaza_replay.load_sources(config, names)
    assert list(sources) == names
    session = dict(site_id=config["site_id"], session_id="benchmark", start_tick=4670, stop_tick=4910)
    counters = build_counters(sources, session, dict.fromkeys(names, (960, 540)), dict.fromkeys(names, 30))
    assert set(counters) == set(names)
    assert len({c.zone.zone_id for c in counters.values()}) == count


def test_track_lag_across_partitions_and_equal_timestamps():
    records = [(1, "CAM02", 6, 10, 1000, 1030), (1, "CAM01", 0, 3, 1000, 1050),
               (2, "CAM01", 0, 4, 1100, 1320), (2, "CAM02", 6, 11, 1100, 1200)]
    stats = queue(records)
    assert stats["peak_records"] == 2 and stats["at_last_publish"] == 2
    assert stats["drained_ms"] == 220 and stats["wait_ms"]["p50"] == 75
    with pytest.raises(ValueError, match="clock"):
        queue([(1, "CAM01", 1, 2, 1200, 1199)])
    assert distribution([]) is None


def test_matrix_requires_same_segment_and_detects_tracking_changes():
    runs = [dict(round=r, mode=m, count=n, session=f"{r}-{m}-{n}", start_tick=4670, ticks=240,
                 cameras=[f"CAM{i:02d}" for i in range(1, n+1)], model={}, tracking_sha256=str(n))
            for r in ("r1", "r2") for m, n in (("full", 1), ("full", 3), ("full", 7), ("worker", 7), ("spark", 7))]
    assert check_matrix(runs) == {1: 1, 3: 1, 7: 1}
    with pytest.raises(ValueError, match="two rounds"):
        check_matrix(runs[:-1])
    runs[-1]["tracking_sha256"] = "changed"
    assert check_matrix(runs)[7] == 2
    runs[-1]["start_tick"] += 1
    with pytest.raises(ValueError, match="timeline"):
        check_matrix(runs)


def test_first_commit_only_and_last_tick_in_half_open_window(tmp_path):
    row = dict(camera_id="CAM03", hits=[dict(line_id="L", frame_id=22, track_id=2),
                                       dict(line_id="L", frame_id=22, track_id=3)],
               metrics=[dict(window_end="1970-01-01T00:00:02.400Z")])
    for batch in [1, 2]:
        folder = tmp_path / "spark" / "updates" / f"{batch:012d}"
        folder.mkdir(parents=True)
        (folder / "part-1.json").write_text(json.dumps(row))
    hits, metrics = output_timings(tmp_path, dict(saved_ms={"2": 9000, "1": 6500}),
                                   {(23, "CAM03"): 4000}, {("CAM03", 22): 3700})
    assert list(hits.values()) == [2800, 2800]
    assert list(metrics.values()) == [2500]
