"""Local V7 assets are optional in a fresh checkout."""
import json

import cv2
import pandas as pd
import pytest
import yaml

from dashboard.frames import PREVIEWS, targets
from dashboard.session import CAMERAS, ROOT, RUNS, assemble, build


def test_preview_alignment():
    timeline = yaml.safe_load((ROOT / "producer/video_sources.yaml").read_bytes())["timeline"]
    for name in CAMERAS:
        frames = targets(timeline, name)
        assert list(frames.values()) == list(range(99, 20900, 100)) + [20982]
        assert frames[99 + {"CAM03": 2, "CAM04": 3}.get(name, 0)] == 99
    frames = targets(timeline, "CAM07")
    assert frames[8299] == 8299 and frames[8410] == 8399 and frames[20993] == 20982


@pytest.fixture
def inputs():
    df = pd.MultiIndex.from_product([CAMERAS, range(0, 21000, 100)],
                                    names=["camera_id", "start_tick"]).to_frame(index=False)
    df["complete"] = df.start_tick.ne(20900)
    df["stop_tick"] = df.start_tick + 100
    df["zone_id"] = df.camera_id
    zones = df.assign(site_id="PLAZA_01", session_id="session_001", occupancy=0., density_m2=0., mean_1m=0.)
    lines = zones.assign(IN=1, OUT=2, FORWARD=3, REVERSE=5, flow_confirmed_1m=8.)
    scores = df.assign(flag=False, score=0., ai_start=False, ready_tick=0, active="")
    quality = df.assign(baseline_active="", display_active="", status="OK")
    quality.loc[~df.complete, "status"] = "NO_DATA"
    return zones, lines, scores, quality


def test_assemble(inputs):
    result = assemble(*inputs)
    assert result.iloc[0].flow == 8 and result.iloc[0].occupancy == 0
    assert result.flow.isna().sum() == result.occupancy.isna().sum() == 7
    inputs[3].loc[0, "status"] = "NO_DATA"
    with pytest.raises(ValueError, match="không khớp"):
        assemble(*inputs)


def test_reject_duplicate(inputs):
    inputs[1].loc[1, "start_tick"] = 0
    with pytest.raises(ValueError, match="duy nhất"):
        assemble(*inputs)


@pytest.mark.skipif(not (RUNS / "count_uncertain/windows.csv").exists(), reason="Needs local Plaza V7 runs")
def test_plaza_replay():
    session = build()
    json.dumps(session, allow_nan=False)
    cams = {c["name"]: c for c in session["cameras"]}
    assert tuple(cams) == CAMERAS
    assert len(session["events"]) == 132
    for c in cams.values():
        assert {line["line_type"] for line in c["lines"]} == {"boundary", "flow"}
        assert len(c["rows"]) == 210
        assert c["rows"][83]["source_ticks"] == (99 if c["name"] == "CAM07" else 100)
        assert [r["start_tick"] for r in c["rows"] if r["occupancy"] is None] == [8300, 20900]
        assert c["rows"][-1]["source_ticks"] == 83
    forecasts = pd.read_csv(RUNS / "gd52/forecasts.csv")
    assert len(forecasts) == 1554
    for f in forecasts.itertuples():
        r = cams[f.camera_id]["rows"][f.target_start_tick // 100 - 1]
        value = r["mean_1m"] if f.kind == "zones" else r["flow_confirmed_1m"] * f.minutes
        assert value == pytest.approx(f.prediction, abs=1e-6)


@pytest.mark.skipif(not PREVIEWS.exists(), reason="Needs local thumbnails")
def test_all_previews():
    for name in CAMERAS:
        for tick in [*range(99, 20900, 100), 20982]:
            frame = cv2.imread(str(PREVIEWS / name / f"{tick}.jpg"))
            assert frame is not None and frame.shape == (450, 800, 3)
