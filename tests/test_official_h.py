"""The demo must emit H, and the archived H replay must use the measured windows."""
import hashlib
import json

import numpy as np
import pytest

from ai_service.config import load_yaml
from dashboard import official
from dashboard.live import snapshot
from producer.plaza_replay import SOURCES, frame_event, load_sources
from streaming.contracts import encode_event
from workers import plaza_h_runtime as runtime
from workers.camera_events import build_counters
from workers.inference_worker import counter_for_session
from workers.plaza_e import Hit, TARGET


def test_dashboard_selection():
    cameras = ["CAM01", "CAM07"]
    for size in (None, 640):
        assert counter_for_session(None, True, cameras, True, size) == "H"
    assert counter_for_session(None, False, cameras, True, 640) == "legacy"
    assert counter_for_session(None, True, ["CAM01"], True, 640) == "E"
    assert counter_for_session("E", True, cameras, True, 960) == "E"
    assert counter_for_session("legacy", True, cameras, True, 640) == "legacy"
    with pytest.raises(ValueError, match="640"):
        counter_for_session(None, True, cameras, True, 960)
    with pytest.raises(ValueError, match="CAM07"):
        counter_for_session("H", True, ["CAM01"], True, None)
    with pytest.raises(ValueError, match="publish-events"):
        counter_for_session("H", True, cameras, False, None)


def test_detail_integration_and_clock(monkeypatch):
    cfg = load_yaml(SOURCES)
    # Keep the real timeline and gap. A fresh clone has no local MP4 files.
    monkeypatch.setattr("producer.plaza_replay.read_video_info", lambda path: dict(
        source_fps=10, width=960, height=540, total_frames=21000))
    sources = load_sources(cfg, ["CAM01", "CAM07"])
    report = dict(site_id=cfg["site_id"], session_id="demo-test", start_tick=8377, stop_tick=8400)
    rows = []
    class Detail:
        def __init__(self, source):
            self.count = 0
            assert source.camera_id == "CAM07"
        def boxes(self, batch):
            if any(e["camera_id"] == "CAM07" for e in batch[0]):
                self.count += 1
                return []
        def track(self, boxes):
            rows.append(boxes)
            return []
    monkeypatch.setattr(runtime, "DetailGPU", Detail)
    monkeypatch.setattr(runtime, "Zoom", lambda: None)
    counters = build_counters(sources, report, dict.fromkeys(sources, (960, 540)),
                              dict.fromkeys(sources, 30), counter="H")
    cam = counters["CAM07"]
    h = cam.plaza_h
    assert counters["CAM01"].plaza_h is None
    assert counters["CAM01"].plaza_e is not None
    # Keep the real H adapter, zone windows, timestamps and serialization. Only
    # replace the image-dependent decision with a known delayed crossing.
    def add(t, tracks, main, hits, end):
        return [Hit(TARGET, 1500000001, "FORWARD", 8379, 8380, 433, 93, "zoom")] if t == 8399 else []
    monkeypatch.setattr(h.flow, "update", add)
    all_records = []
    image = np.zeros((540, 960, 3), np.uint8)
    for t in range(8377, 8400):
        items = [frame_event(s, t, report["site_id"], report["session_id"]) for s in sources.values()]
        present = [e for e in items if e["frame_status"] == "available"]
        view = h.prepare(t, (present, [image for _ in present], 0))
        raw = dict(items[-1], detection_count=None if t == 8378 else 0, tracks=[])
        if t == 8377:
            with pytest.raises(ValueError, match="aligned"):
                cam.update(raw)
            with pytest.raises(ValueError, match="aligned"):
                cam.update(raw, view=runtime.DetailInput(t + 1, image, []))
            assert cam.next_tick == t
        assert (view.frame is None) == (t == 8378)
        all_records.extend(cam.update(raw, view=view))
    assert rows[1] is None and h.detail.count == 22
    crossing, = [r for topic, r in all_records if topic == "zone-crossings"]
    assert crossing["frame_id"] == cam.clock.source_frame(8380)
    assert crossing["timestamp"] == cam.stamp(8380)
    assert crossing["track_id"] == 1500000001 and crossing["line_type"] == "flow"
    assert {topic for topic, _ in all_records} == {"camera-metrics", "zone-state", "zone-crossings"}
    assert sum(r["frames_missing"] for topic, r in all_records if topic == "camera-metrics") == 1
    assert all(r["inflow"] == r["outflow"] == r["occupancy"] == 0
               for topic, r in all_records if topic == "zone-state")
    for topic, record in all_records:
        key, value = encode_event(topic, record)
        assert key and json.loads(value) == record


def test_windows_benchmark_config_on_lf_checkout(tmp_path):
    config = tmp_path / "geometry.yaml"
    content = b"site_id: PLAZA_01\r\n"
    config.write_bytes(content)
    measured = hashlib.sha256(content).hexdigest()
    assert official.config_digest(config) == measured
    config.write_bytes(content.replace(b"\r\n", b"\n"))
    assert official.config_digest(config) == measured
    config.write_bytes(b"site_id: PLAZA_02\n")
    assert official.config_digest(config) != measured


def test_no_stale_counter_label(tmp_path):
    profile = tmp_path / "worker/profile.json"
    profile.parent.mkdir()
    opts = (dict(session="abc", phase="running", start=0, ticks=120), tmp_path,
            [dict(name="CAM01", rows=[])], {}, set())
    assert "counter" not in snapshot(*opts)
    profile.write_text(json.dumps(dict(session="abc", counter="H", imgsz=640)))
    assert snapshot(*opts)["counter"] == "H"
    profile.write_text(json.dumps(dict(session="other", counter="E", imgsz=640)))
    with pytest.raises(ValueError, match="profile"):
        snapshot(*opts)


@pytest.mark.skipif(not (official.RUNS / official.H_RUN / "run35/live/0.json").exists(),
                    reason="Needs local H benchmark")
def test_dashboard_matches_official_h():
    payload = official.build()
    assert payload["counter"] == "H" and payload["ticks"] == 21000
    assert len(payload["cameras"]) == 7 and len(payload["points"]) == 210
    assert len(payload["events"]) == 131
    assert payload["scores"]["all"]["f1"] == pytest.approx(0.764202335)
    assert payload["scores"]["test"]["f1"] == pytest.approx(124/137)
    assert payload["scores"]["cam07"]["f1"] == pytest.approx(40/41)
    assert payload["measured"]["fps"] == pytest.approx(69.9981653)
    assert payload["measured"]["images"] == 146999
    assert payload["photoScore"]["images"] == 115 and payload["photoScore"]["exact"] == 89
    assert round(payload["photoScore"]["mae"], 3) == 0.261
    for c in payload["cameras"]:
        assert len(c["rows"]) == 210
        assert [r["start_tick"] for r in c["rows"] if r["occupancy"] is None] == [8300]
        assert c["rows"][-1]["source_ticks"] == 100
        assert c["rows"][-1]["last"] == 20999
    cam = payload["cameras"][-1]
    assert cam["name"] == "CAM07" and cam["rows"][83]["flow"] is None
    assert cam["rows"][192]["FORWARD"] == 1
    html = official.render(payload, "photos")
    assert "/*SESSION*/" not in html and '"photoBase":"photos"' in html
    assert "/*STYLE*/" not in html and "/*APP*/" not in html
