import json
from types import SimpleNamespace

import pytest

from dashboard.live import snapshot
from evaluation.report_gd62 import matrix
from streaming.live import LiveWindows
from streaming.rules import RuleState
from ai_service.config import load_yaml, REPO_ROOT


def test_wait_for_spark_and_matching_hits(tmp_path):
    path = tmp_path / "worker/live"
    path.mkdir(parents=True)
    meta = dict(session="s", phase="done", start=1200, ticks=220)
    cams = [dict(name="CAM01", rows=[])]
    hit = ("CAM01", "F1", 4, 1260, "FORWARD")
    metrics = {("CAM01", 1300): (100, 0, 5.1), ("CAM01", 1400): (100, 0, 5.2)}
    for t in [1200, 1300]:
        data = dict(session="s", rows={"CAM01": dict(start_tick=t, source_ticks=100)},
                    threshold=.5, points=[], events=[], hits=[hit] if t == 1200 else [], ready_ms=1)
        (path / f"{t}.json").write_text(json.dumps(data))
    assert snapshot(meta, tmp_path, cams, metrics, set())["end"] == 1200
    assert snapshot(meta, tmp_path, cams, {}, {hit})["end"] == 1200
    result = snapshot(meta, tmp_path, cams, metrics, {hit})
    assert result["done"] and result["end"] == 1400
    assert [r["camera_avg"] for r in result["cameras"][0]["rows"]] == [5.1, 5.2]
    assert cams[0]["rows"] == []
    metrics["CAM01", 1300] = (99, 1, 5.1)
    with pytest.raises(ValueError, match="discrepancy"):
        snapshot(meta, tmp_path, cams, metrics, {hit})
    with pytest.raises(ValueError, match="Incompatible"):
        snapshot(dict(meta, session="other"), tmp_path, cams, metrics, {hit})


def test_gd62_matrix():
    rows = [dict(count=n, session=str(n), start_tick=1200, ticks=820, model="v7",
                 cameras=[f"CAM{i:02d}" for i in range(1, n+1)]) for n in (1, 3, 7)]
    matrix(rows)
    with pytest.raises(ValueError):
        matrix(rows[:2])
    with pytest.raises(ValueError):
        matrix(rows[:2] + [dict(rows[2], start_tick=0)])


def test_live_warmup_and_gap(tmp_path):
    from collections import deque, Counter
    from datetime import datetime, timezone
    import numpy as np
    cfg = load_yaml(REPO_ROOT / "configs/alert_rules.yaml")
    clock = SimpleNamespace(fps=10, ticks=20983, epoch=datetime(1970, 1, 1, tzinfo=timezone.utc))
    state = RuleState(cfg, clock, "PLAZA_01", "s", "CAM01", "Z_E", "F1", 49)
    live = LiveWindows.__new__(LiveWindows)
    live.states = {"CAM01": state}
    live.path, live.session, live.delay, live.cfg = tmp_path, "s", 20, cfg
    live.model = SimpleNamespace(score_samples=lambda x: np.array([-.6]*len(x)))
    live.context, live.threshold, live.flag = {"CAM01": deque(maxlen=6)}, .5, {"CAM01": False}
    for i in range(9):
        n = 99 if i == 8 else 100
        live.finalize(i*100, dict(hits=[], valid=n, points={"CAM01": []}, seen={"CAM01": n},
                                  frame={}, dots=[], confirmed=Counter(CAM01=2)))
        block = json.loads((tmp_path / f"{i*100}.json").read_bytes())
        row = block["rows"]["CAM01"]
        assert row["flow_confirmed_1m"] == (12 if 5 <= i < 8 else None)
        assert row["score"] == (.6 if 6 <= i < 8 else None)
        assert row["occupancy"] == (0 if n == 100 else None)
        if n < 100:
            assert all(row[key] is None for key in ("flow", "IN", "OUT", "FORWARD", "REVERSE"))
        assert len(block["events"]) == int(i == 6)
