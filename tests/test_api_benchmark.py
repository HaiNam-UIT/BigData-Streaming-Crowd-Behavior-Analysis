import csv
from threading import Event, Lock, Thread

import pytest

from ai_service.metrics import Metrics
from evaluation.benchmark_detection_api import summarize, timeline


def test_window_drops_late_results_and_frame_weighted_latency():
    common = dict(status="ok", queue=1, decode=3, infer=40, server=50, http=55, ahead=0)
    rows = [
        dict(common, frames=4, end=10.05, latency=50),
        dict(common, frames=3, end=11.2, latency=300),
        dict(status="dropped", frames=7, end=10.5),
        dict(status="error", frames=1, end=10.6),
    ]
    stats = summarize(rows, 10, 1)
    assert stats["offered"] == 15 and stats["completed"] == 7
    assert stats["dropped"] == 7 and stats["errors"] == 1
    assert stats["fps_in_window"] == 4 and stats["on_time"] == 4
    assert stats["fps_with_drain"] == pytest.approx(7 / 1.2)
    assert stats["latency_ms"] == {"p50": 50, "p95": 300}
    assert not stats["met_target"]


def test_replay_rejects_incomplete_tick(tmp_path):
    with (tmp_path / "manifest.csv").open("w", newline="") as stream:
        csv.writer(stream).writerows([
            ["tick", "camera_id", "frame_id", "timestamp", "file"],
            [1, "CAM01", 1, "1970-01-01T00:00:00.100Z", "f.jpg"]])
    with pytest.raises(ValueError, match="seven"):
        timeline(tmp_path, 1)


def test_bounded_metrics_and_error_cleanup():
    metrics = Metrics(capacity=2)
    for t in (1, 2, 4):
        metrics.record(200, dict(frames=7, queue=t, decode=t, infer=t, server=t))
    state = metrics.snapshot()
    assert state["frames_total"] == 21 and state["recent_requests"] == 2
    assert state["latency_ms"]["infer"]["p50"] == 3
    with pytest.raises(RuntimeError):
        with metrics.acquire(Lock(), {}):
            raise RuntimeError()
    assert metrics.snapshot()["busy"] == 0


def test_queue_depth_excludes_active_request():
    metrics, lock, entered = Metrics(), Lock(), Event()
    sample = {}

    class NotifyingLock:
        def __enter__(self):
            entered.set()
            lock.acquire()

        def __exit__(self, *args):
            lock.release()

    def infer():
        with metrics.acquire(NotifyingLock(), sample):
            pass

    with metrics.acquire(lock, {}):
        thread = Thread(target=infer)
        thread.start()
        assert entered.wait(timeout=5)
        state = metrics.snapshot()
        assert state["waiting"] == state["peak_waiting"] == state["busy"] == 1
    thread.join(timeout=5)
    assert sample["ahead"] == 1
    assert metrics.snapshot()["waiting"] == 0
