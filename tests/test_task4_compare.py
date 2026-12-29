"""Check that local preparation and work already taken from Kafka both count."""
import json

import pytest

from evaluation.task4_compare import compare


def make_trace(root, skip=False):
    directory = root / "run"
    worker = directory / "worker"
    worker.mkdir(parents=True)
    (directory / "trial.json").write_text(json.dumps(dict(start=0, ticks=120)), encoding="utf8")
    (worker / "summary.json").write_text("{}", encoding="utf8")
    times = dict(ticks=[dict(tick=i, done_ms=10000 + i*100 + 250) for i in range(120)],
                 receipts=[[i, "CAM01", 2, i, 10000 + i*100, 10000 + i*100+1] for i in range(120)])
    if skip:
        times["receipts"].pop(0)
    (worker / "timing.json").write_text(json.dumps(times), encoding="utf8")
    return dict(session="run", start_tick=0, ticks=120, count=1, missing=0, images=120, target_fps=10,
                model={"model":"plaza-yolo26n-v7.pt", "imgsz":960},
                pipeline_fps=9.1, live=dict(windows=[dict(end=100)], display_fps=8.5,
                e2e_ms=dict(p50=2330,p95=2330)), tail_ms=250,
                backlog=dict(at_last_publish=1,peak_records=4), worker_latency_ms={"p95":250},
                cpu_mean=45,gpu_mean=15, gpu_samples=11, vram_max_mib=300,available_ram_min_mib=180,
                events={"zone-crossings":2},spark_ms={"p95":3000},tracking_sha256="example")


def test_use_full_worker_span_and_count_outstanding_work(tmp_path):
    result = compare(make_trace(tmp_path), tmp_path, tmp_path)
    assert result["worker_fps"] == round(120 / 12.15, 2)
    assert result["kafka_pending"] == 1
    assert result["unfinished"] == 3
    assert result["tail_s"] == 0.25
    assert result["dashboard_p95_s"] == 2.33
    assert result["missing_gpu_samples"] == 0


def test_reject_incomplete_receipts(tmp_path):
    with pytest.raises(ValueError, match="Incomplete"):
        compare(make_trace(tmp_path, True), tmp_path, tmp_path)
