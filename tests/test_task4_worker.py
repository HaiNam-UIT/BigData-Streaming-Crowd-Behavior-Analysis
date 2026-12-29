"""Simulate an aligned session through the complete local worker without Kafka."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from workers import gpu_batch
from workers import inference_worker as worker


@pytest.mark.parametrize("overlap,preseek", [(False,False), (False,True), (True,False)])
def test_local_worker_order_and_seek(monkeypatch, tmp_path, overlap, preseek):
    timeline = []
    clock = SimpleNamespace(source_frame=lambda tick: tick + 2, ticks=100)
    source = SimpleNamespace(width=1920, height=1080, clock=clock)
    report = dict(site_id="PLAZA_01", session_id="test", start_tick=3, stop_tick=8)
    config = {"site_id":"PLAZA_01", "video":{"resize_width":960}}

    class TestCamera:
        def __init__(self, src, width):
            self.source = src
            self.stats = {}

        def seek(self, pos):
            timeline.append(("seek", pos))

        def read(self, row):
            return np.full((2, 2), row["tick"], dtype=np.uint8)

        def update(self, event, result):
            assert result == event["tick"]
            timeline.append(("track",result))
            return event

        def close(self):
            timeline.append(("closed",None))

    class TestGPU:
        def __init__(self, sizes, imgsz):
            assert sizes == [(960,540)] and imgsz == 640
            self.health = dict(model="plaza-yolo26n-v7.pt")

        def infer(self, batch, cameras, timing, dashboard, previews):
            rows, frames, timing["decode_ms"] = batch
            assert len(rows) == len(frames) == 1
            return {"CAM01":int(frames[0][0,0])}

    monkeypatch.setattr(worker,"Camera",TestCamera)
    monkeypatch.setattr(worker,"load_yaml",lambda path: config)
    monkeypatch.setattr(worker,"session_sources",lambda *_: {"CAM01":source})
    monkeypatch.setattr(worker,"Consumer",lambda conf: Mock())
    monkeypatch.setattr(worker,"broker",lambda: "local")
    monkeypatch.setattr(worker,"subscribe",lambda *_: timeline.append(("subscribe",None)))
    monkeypatch.setattr(worker,"consume_ticks",lambda *_: (
        [dict(camera_id="CAM01", tick=k, frame_status="available")] for k in range(3,8)))
    monkeypatch.setattr(gpu_batch,"LocalGPU",TestGPU)
    out = tmp_path / "session"
    worker.run(report, out, "", "jpg", 1, local_gpu=True, gpu_imgsz=640,
               trace=True, overlap=overlap, preseek=preseek)
    expected = [("seek",5)] if (overlap or preseek) else []
    assert timeline == expected+[("subscribe",None)]+[("track",t) for t in range(3,8)]+[("closed",None)]
    assert [r["tick"] for r in json.loads((out/"timing.json").read_bytes())["ticks"]] == list(range(3,8))
    assert [json.loads(r)["tick"] for r in (out/"frames.jsonl").read_text().splitlines()] == list(range(3,8))
