from concurrent.futures import ThreadPoolExecutor
from jsonschema import ValidationError
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from ai_service.config import load_yaml
from ai_service.detection_api import FrameResult
from producer import plaza_replay as replay
from workers.frame_stream import TickBuffer, consume_ticks, subscribe
from workers.inference_worker import Camera, infer


@pytest.fixture
def sources(monkeypatch):
    monkeypatch.setattr(replay, "read_video_info", lambda path: {
        "source_fps": 10, "total_frames": 21000, "width": 1920, "height": 1080})
    return replay.load_sources(load_yaml(replay.SOURCES))


def event(src, tick, session="run"):
    return replay.frame_event(src, tick, "P", session)


def test_mixed_partitions_duplicates_and_shared_partition(sources):
    buf = TickBuffer(sources, "P", "run", 8377, 8380)
    assert buf.accept(0, b"CAM01", event(sources["CAM01"], 8377, "other")) is None
    ready = []
    for i, (name, src) in enumerate(sources.items()):
        for t in range(8377, 8380):
            row = event(src, t)
            batch = buf.accept(i % 2, name.encode(), row)
            if batch:
                ready.append(batch)
            if t == 8377:
                assert buf.accept(i % 2, name.encode(), row) is None
    assert [b[0]["tick"] for b in ready] == [8377, 8378, 8379]
    assert [b[-1]["frame_id"] for b in ready] == [8377, None, 8390]
    assert buf.duplicates == 7 and not buf.pending


@pytest.mark.parametrize("field,value", [
    ("tick", 1), ("source_uri", "different.mp4"), ("frame_id", 8),
    ("timestamp", "1970-01-01T00:00:02Z"), ("frame_status", "missing"),
])
def test_wrong_event_never_enters_tracker(sources, field, value):
    buf = TickBuffer(sources, "P", "run", 0, 3)
    row = event(sources["CAM01"], 0)
    row[field] = value
    with pytest.raises((ValueError, ValidationError)):
        buf.accept(0, b"CAM01", row)
    assert not buf.pending


def test_jump_partition_or_skip_tick(sources):
    src = sources["CAM01"]
    buf = TickBuffer({"CAM01": src}, "P", "run", 0, 3)
    buf.accept(0, b"CAM01", event(src, 0))
    with pytest.raises(ValueError, match="Partition"):
        buf.accept(1, b"CAM01", event(src, 1))
    with pytest.raises(ValueError, match="Expected"):
        buf.accept(0, b"CAM01", event(src, 2))


def test_expired_report_rejected_before_polling():
    consumer = Mock()
    consumer.get_watermark_offsets.return_value = (100, 200)
    with pytest.raises(ValueError, match="Expired"):
        subscribe(consumer, dict(topic="camera-frames", offsets={"1": [20, 30]}))
    consumer.assign.assert_not_called()


def test_live_starts_at_high_offsets_and_times_out_without_records(sources):
    consumer = Mock()
    consumer.get_watermark_offsets.return_value = (100, 200)
    consumer.poll.return_value = None
    report = dict(topic="camera-frames")
    subscribe(consumer, report)
    assert [tp.offset for tp in consumer.assign.call_args.args[0]] == [200] * 7
    buf = TickBuffer(sources, "P", "run", 0, 3)
    with pytest.raises(TimeoutError, match="CAM07"):
        next(consume_ticks(consumer, buf, report, timeout=0))


def test_batch_missing_and_mislabelled_response(sources):
    cameras = {name: SimpleNamespace(size=(960, 540), image=Mock(return_value=b"fake"))
               for name in sources}
    events = [event(src, 8378) for src in sources.values()]
    replies = [dict(camera_id=e["camera_id"], frame_id=e["frame_id"], timestamp=e["timestamp"],
                    width=960, height=540, detections=[]) for e in events[:-1]]
    client = Mock()
    client.post.return_value.raise_for_status.return_value.json.return_value = replies
    with ThreadPoolExecutor(2) as pool:
        assert infer(client, cameras, [events[-1]], pool, "jpg") == {}
        client.post.assert_not_called()
        result = infer(client, cameras, events, pool, "jpg")
        assert len(result) == 6 and "CAM07" not in result
        assert len(client.post.call_args.kwargs["files"]) == 6
        cameras["CAM07"].image.assert_not_called()
        replies.reverse()
        with pytest.raises(ValueError, match="mismatch"):
            infer(client, cameras, events, pool, "jpg")
        client.post.side_effect = httpx.ReadTimeout("slow")
        with pytest.raises(httpx.ReadTimeout):
            infer(client, cameras, events, pool, "jpg")


def test_real_bytetrack_isolated_and_gap_advances_clock(sources):
    first = Camera(sources["CAM07"], 960)
    other = Camera(sources["CAM01"], 960)
    assert first.tracker is not other.tracker

    def update(camera, tick, left):
        row = event(camera.source, tick)
        detections = [] if left is None else [dict(xyxy=[left, 20, left + 50, 170], confidence=.9)]
        result = FrameResult(camera_id=row["camera_id"], frame_id=row["frame_id"], timestamp=row["timestamp"],
                             width=960, height=540, detections=detections)
        return camera.update(row, result)

    before = update(first, 8377, 30)
    second = update(other, 8377, 500)
    assert before["tracks"][0]["bottom_center_xy"] == [55, 170]
    assert second["tracks"][0]["bottom_center_xy"] == [525, 170]
    gap = first.update(event(first.source, 8378), None)
    empty = update(other, 8378, None)
    assert gap["detection_count"] is None and gap["tracks"] == []
    assert empty["detection_count"] == 0 and empty["tracks"] == []
    after = update(first, 8379, 32)
    assert after["tracks"][0]["track_id"] == before["tracks"][0]["track_id"]
    assert first.tracker.frame_id == 3 and other.tracker.frame_id == 2


def test_audit_checks_geometry_and_local_identity():
    from evaluation.check_inference_worker import track_ids

    track = dict(track_id=1, bbox_xyxy=[10, 5, 50, 80], bottom_center_xy=[30, 80], confidence=.9)
    row = dict(camera_id="CAM01", tick=1, frame_width=960, frame_height=540, tracks=[track])
    assert track_ids(row) == {1}
    with pytest.raises(ValueError, match="Invalid track"):
        track_ids(dict(row, tracks=[track, track]))
    track["bottom_center_xy"] = [30, 79]
    with pytest.raises(ValueError, match="Invalid track"):
        track_ids(row)
