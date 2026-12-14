import json
from datetime import datetime, timezone

import pytest

from evaluation.check_spark_stream import latest, reference
from streaming.crowd_stream_job import prepare, topology


def test_plaza_has_one_camera_per_zone():
    site, owners, lines = topology()
    assert site == "PLAZA_01" and len(owners) == 7
    assert {c for c, _ in lines.values()} == set(owners.values())
    for camera in owners.values():
        assert {kind for c, kind in lines.values() if camera == c} == {"boundary", "flow"}


def test_guard_checkpoint(tmp_path):
    prepare(tmp_path, dict(session="one", watermark=90))
    prepare(tmp_path, dict(session="one", watermark=90))
    with pytest.raises(ValueError, match="separate"):
        prepare(tmp_path, dict(session="two", watermark=90))
    with pytest.raises(ValueError, match="separate"):
        prepare(tmp_path, dict(session="one", watermark=60))


def test_latest_uses_committed_batches_only(tmp_path):
    for i in range(3):
        path = tmp_path / "updates" / f"{i:012d}"
        path.mkdir(parents=True)
        row = dict(camera_id="CAM01", window_start="1970-01-01T00:01:00Z", occupancy=i)
        (path / "part-0.json").write_text(json.dumps(row))
        if i < 2:
            (path / "_SUCCESS").touch()
    assert list(latest(tmp_path).values())[0]["occupancy"] == 1


def metric(start, n, count):
    return ("camera-metrics", dict(camera_id="CAM01", window_start=start, frames_observed=n,
                                   frames_missing=10 - n, person_count_end=count,
                                   person_count_avg=count, person_count_max=count))


def snapshot(start, occupancy):
    return ("zone-state", dict(zone_id="Z_E", window_start=start, occupancy=occupancy,
                               inflow=0 if occupancy is not None else None, outflow=0 if occupancy is not None else None))


def test_weighting_gap_and_empty():
    t = "1970-01-01T00:00:40Z"
    t2 = "1970-01-01T00:01:00Z"
    events = [metric(t, 5, 3), metric("1970-01-01T00:00:50Z", 10, 0), snapshot(t, 0),
              metric(t2, 0, None), snapshot(t2, None)]
    first, second = dict(reference(events, {"Z_E": "CAM01"})).values()
    assert first["person_count_avg"] == 1 and first["frames_missing"] == 5
    assert first["person_count_end"] == first["occupancy"] == 0
    assert second["person_count_avg"] is None and second["occupancy"] is None


def test_exact_boundary_and_flow_are_separate():
    ts = "1970-01-01T00:01:00Z"
    hit = dict(timestamp=ts, camera_id="CAM01", line_id="F_CAM01_01", direction="FORWARD", edge_id=None)
    events = [metric(ts, 10, 1), snapshot(ts, 1), ("zone-crossings", hit)]
    key, result = next(reference(events, {"Z_E": "CAM01"}))
    assert key[1] == datetime(1970, 1, 1, 0, 1, tzinfo=timezone.utc)
    assert result["inflow"] == result["outflow"] == 0
    assert result["forward"] == 1 and result["lines"][0]["edge_id"] is None
