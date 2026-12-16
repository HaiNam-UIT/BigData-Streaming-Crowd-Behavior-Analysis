from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from ai_service.virtual_line import LineCountingConfig, VirtualLine, Zone
from streaming.contracts import encode_event
from workers.camera_events import CameraEvents, EventPublisher, TOPICS


def camera(stop, missing=(), start=0, track_buffer=10):
    clock = SimpleNamespace(epoch=datetime(1970, 1, 1, tzinfo=timezone.utc), fps=10,
                            source_frame=lambda t: None if t in missing else t + 11)
    source = SimpleNamespace(clock=clock, zone_id="Z", camera_id="CAM01")
    session = dict(site_id="P", session_id="demo", start_tick=start, stop_tick=stop)
    zone = Zone("Z", "CAM01", ((0, 0), (50, 0), (50, 100), (0, 100)))
    lines = [VirtualLine("L", "CAM01", 50, 0, 50, 100, zone_id="Z"),
             VirtualLine("F", "CAM01", 30, 0, 30, 100, line_type="flow")]
    cfg = LineCountingConfig(fps=10, min_dwell_seconds=.2, max_gap_seconds=.5, cooldown_seconds=1)
    return CameraEvents(source, session, zone, lines, cfg, camera_seconds=1, zone_seconds=1, track_buffer=track_buffer)


def frame(cam, t, *xs):
    frame_id = cam.clock.source_frame(t)
    return dict(site_id="P", session_id="demo", camera_id="CAM01", tick=t, frame_id=frame_id,
                timestamp=cam.stamp(t), frame_status="available" if frame_id is not None else "missing",
                detection_count=len(xs) if frame_id is not None else None,
                tracks=[dict(track_id=i, bottom_center_xy=[x, 50]) for i, x in enumerate(xs, 1)])


def apply(cam, frames):
    results = {topic: [] for topic in TOPICS}
    for row in frames:
        for topic, record in cam.update(row):
            encode_event(topic, record)
            results[topic].append(record)
    return results


def test_occlusion_does_not_increment_stream_window_or_change_occupancy():
    cam = camera(7)
    cam.cfg.occlusion_ratio = .20
    cam.lines[0] = VirtualLine("L", "CAM01", 0, 60, 100, 60, zone_id="Z")
    rows = []
    for tick, bottom in enumerate([80, 80, 45, 45, 45, 45, 45]):
        row = frame(cam, tick, 40)
        row["tracks"][0].update(bottom_center_xy=[40, bottom], bbox_xyxy=[30, 5, 50, bottom])
        rows.append(row)
    result = apply(cam, rows)
    assert result["zone-crossings"] == []
    zone, = result["zone-state"]
    assert (zone["occupancy"], zone["inflow"], zone["outflow"]) == (1, 0, 0)


def test_flow_endpoint_consensus_keeps_distinct_people_across_window_boundary():
    cam = camera(14, start=6)
    cam.cfg.endpoint_consensus_lines = ("F",)
    rows = []
    for tick, x in enumerate([45, 40, 35, 25, 20, 15, 10, 5], start=6):
        row = frame(cam, tick, x, x, x)
        for track, y in zip(row["tracks"], [6, 8, 7 if tick in (8, 9) else 1]):
            track["bottom_center_xy"] = [x, y]
        rows.append(row)
    events = apply(cam, rows)["zone-crossings"]
    assert [(e["track_id"], e["frame_id"]) for e in events] == [(1, 20), (2, 20)]


def test_boundary_confirmation_delayed_across_windows():
    cam = camera(14, start=7)
    first = apply(cam, [frame(cam, t, x, x) for t, x in enumerate([65, 60, 40], 7)])
    assert first["zone-state"] == [] and first["zone-crossings"] == []
    assert first["camera-metrics"][0]["window_start"] == cam.stamp(7)
    first_confirmed = apply(cam, [frame(cam, t, 40, 40) for t in (10, 11)])
    old, = first_confirmed["zone-state"]
    assert (old["inflow"], old["outflow"], old["occupancy"], old["window_end"]) == (2, 0, 2, cam.stamp(10))
    events = first_confirmed["zone-crossings"]
    assert {e["track_id"] for e in events} == {1, 2}
    assert all((e["timestamp"], e["frame_id"], e["direction"]) == (cam.stamp(9), 20, "IN") for e in events)
    last, = apply(cam, [frame(cam, t) for t in (12, 13)])["zone-state"]
    assert (last["inflow"], last["occupancy"], last["window_end"]) == (0, 0, cam.stamp(14))


@pytest.mark.parametrize("xs,label", [([40, 20, 20, 20], "FORWARD"), ([20, 40, 40, 40], "REVERSE")])
def test_flow_does_not_change_boundary_counts(xs, label):
    cam = camera(4)
    out = apply(cam, [frame(cam, i, x) for i, x in enumerate(xs)])
    event, = out["zone-crossings"]
    assert event["zone_id"] is None and event["direction"] == label
    assert encode_event("zone-crossings", event)[0] == b"CAM01:F"
    zone, = out["zone-state"]
    assert (zone["inflow"], zone["outflow"], zone["occupancy"]) == (0, 0, 1)


def test_gap_and_empty_have_distinct_snapshots():
    cam = camera(11, missing=[9], start=9)
    out = apply(cam, [frame(cam, 9), frame(cam, 10)])
    gap, empty = out["camera-metrics"]
    assert gap["person_count_end"] is None and gap["frames_missing"] == 1
    assert empty["person_count_avg"] == 0 and empty["frames_observed"] == 1
    gap, empty = out["zone-state"]
    for key in ("occupancy", "inflow", "outflow"):
        assert gap[key] is None and empty[key] == 0


def test_missing_frame_excluded_from_average_and_last_seen():
    cam = camera(3, missing=[2])
    out = apply(cam, [frame(cam, 0), frame(cam, 1, 20, 90), frame(cam, 2)])
    metric, = out["camera-metrics"]
    assert metric["person_count_avg"] == 1 and metric["person_count_end"] == 2
    assert out["zone-state"][0]["occupancy"] == 1


def test_unconfirmed_and_expired_tracks():
    cam = camera(20)
    out = apply(cam, [frame(cam, 0, 10), frame(cam, 1, 60)] + [frame(cam, t) for t in range(2, 20)])
    assert not out["zone-crossings"] and not cam.states
    assert len(out["zone-state"]) == 2


def test_last_reactivation_tick_preserves_side_without_bridging():
    cam = camera(36, track_buffer=30)
    rows = [frame(cam, 0, 60)] + [frame(cam, t) for t in range(1, 32)]
    rows += [frame(cam, t, x) for t, x in enumerate([51, 44, 43, 42], 32)]
    event, = apply(cam, rows)["zone-crossings"]
    assert (event["frame_id"], event["direction"]) == (44, "IN")


def test_cam06_reactivation_inside_hysteresis_keeps_stable_side():
    cam = camera(24, track_buffer=30)
    rows = [frame(cam, 0, 40)] + [frame(cam, t) for t in range(1, 18)]
    # ByteTrack recovers the same ID inside the 4 px band, then the track crosses.
    rows += [frame(cam, t, x) for t, x in enumerate([48, 49, 52, 56, 58, 60], 18)]
    out = apply(cam, rows)
    event, = out["zone-crossings"]
    assert (event["timestamp"], event["direction"]) == (cam.stamp(20), "OUT")
    assert [w["outflow"] for w in out["zone-state"]] == [0, 0, 1]


def test_reactivation_after_long_gap_cannot_bridge_a_crossing():
    cam = camera(22, track_buffer=30)
    rows = [frame(cam, 0, 40), frame(cam, 1, 44)] + [frame(cam, t) for t in range(2, 18)]
    rows += [frame(cam, t, 60) for t in range(18, 22)]
    assert not apply(cam, rows)["zone-crossings"]


def test_reject_duplicate_tick_or_id():
    cam = camera(2)
    cam.update(frame(cam, 0))
    with pytest.raises(ValueError, match="Unexpected row"):
        cam.update(frame(cam, 0))
    row = frame(cam, 1, 20, 30)
    row["tracks"][1]["track_id"] = 1
    with pytest.raises(ValueError, match="Invalid observations"):
        cam.update(row)


def test_kafka_delivery_failure_blocks_success_report():
    publisher = EventPublisher.__new__(EventPublisher)
    publisher.producer = Mock()
    publisher.producer.flush.return_value = 1
    with pytest.raises(RuntimeError, match="Timed out"):
        publisher.finish()
