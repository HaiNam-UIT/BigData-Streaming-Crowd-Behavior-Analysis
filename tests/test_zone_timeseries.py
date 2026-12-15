from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from ai_service.config import load_yaml
from ai_service.preprocessing import ReplayTimeline
from evaluation.plaza_crossings import crossings
from spatial.ownership import Ownership
from spatial.plaza import CAMERAS, ROOT
from spatial.recovery import PAIR, Recovery
from spatial.timeseries import aggregate, assign, layout, windows

GEOMETRY = load_yaml(ROOT / "configs/geometry.yaml")
TIMELINE = load_yaml(ROOT / "producer/video_sources.yaml")["timeline"]
CLOCKS = {c: ReplayTimeline.from_config(TIMELINE, c) for c in CAMERAS}
REGISTRY = dict(site_id=GEOMETRY["site_id"], session_id=GEOMETRY["session_id"], routes=[])
MAPPING = layout(GEOMETRY, REGISTRY)
ROUTE = dict(edge_id="test", camera_id="CAM01", line_id="F_CAM01_01", direction="FORWARD",
             from_zone="Z_E", to_zone="Z_N", evidence="synthetic")


def scenario():
    grid = np.full((240, 720), PAIR, dtype=np.uint8)
    owner = Ownership(SimpleNamespace(step=.05, zones=grid), reversed(CAMERAS))
    views = {c: np.empty((0, 2)) for c in CAMERAS}
    return owner, views, Recovery((.2, -.3))


def test_source_is_not_the_zone_and_uncovered_points_stay_separate():
    owner, views, _ = scenario()
    views["CAM02"] = np.array([[45., 70.], [0., 0.]])
    counts, points = assign(owner, views, 1, MAPPING[0], 5)
    assert counts["total"] == 2 and counts["unassigned"] == 1
    assert counts["Z_N"] == 0 and counts["Z_SW"] == 1
    assert points[0][2:4] == (None, None)
    assert points[1][1:4] == ("CAM02", "CAM06", "Z_SW") and points[1][-1]


def test_recovery_uses_five_previous_ticks():
    owner, views, rule = scenario()
    views["CAM02"] = np.array([[0., 0.]])
    ticks, points = aggregate(enumerate([views] * 7), range(7), CLOCKS, owner, rule, MAPPING[0])
    assert ticks.total.tolist() == [0] * 5 + [1, 1]
    assert points.tick.tolist() == [5, 6] and points.recovered.all()


def test_timeline_gap_affects_plaza_and_only_its_local_camera():
    owner, views, rule = scenario()
    span = range(8300, 8501)
    samples = ((t, {c: v for c, v in views.items() if CLOCKS[c].source_frame(t) is not None})
               for t in span)
    ticks, _ = aggregate(samples, span, CLOCKS, owner, rule, MAPPING[0])
    assert ticks.iloc[78].missing_cameras == "CAM07" and pd.isna(ticks.iloc[78].total)
    assert ticks.iloc[79].total == 0
    series, local, routes = windows(ticks, crossings([], GEOMETRY, CLOCKS, "test"), CLOCKS, *MAPPING)
    assert routes.empty and "edge_id" in routes
    assert len(series) == 21 and series.complete.sum() == 7
    assert series.valid_ticks.tolist() == [99] * 7 + [100] * 7 + [1] * 7
    assert series[~series.complete].occupancy.isna().all()
    assert series[series.complete].occupancy.eq(0).all()
    first = local[local.start_tick == 8300]
    assert first[first.camera_id == "CAM07"].crossings.isna().all()
    assert first[first.camera_id != "CAM07"].crossings.eq(0).all()


def test_verified_route_has_one_direction_and_respects_window_edges():
    owner, views, rule = scenario()
    span = range(200)
    ticks, _ = aggregate(((t, views) for t in span), span, CLOCKS, owner, rule, MAPPING[0])
    mapping = layout(GEOMETRY, dict(REGISTRY, routes=[ROUTE]))
    events = pd.DataFrame([dict(camera_id="CAM01", line_id="F_CAM01_01", tick=t,
                                frame_id=t, direction=d) for t, d in
                           [(99, "REVERSE"), (100, "FORWARD"), (100, "FORWARD")]])
    _, local, routes = windows(ticks, events, CLOCKS, *mapping)
    assert routes.crossings.tolist() == [0, 2] and local.crossings.sum() == 3
    assert local[local.direction == "REVERSE"].edge_id.isna().all()


def test_cam07_gap_is_not_an_observed_crossing():
    events = pd.DataFrame([dict(camera_id="CAM07", line_id="L_SE_01", tick=t,
                                frame_id=f, direction="IN") for t, f in [(8378, None), (8379, 8390)]])
    ticks = pd.DataFrame({"tick": [8378, 8379], "complete": [False, True],
                          **{z: [None, 0] for z in MAPPING[0].values()}})
    _, local, _ = windows(ticks, events, CLOCKS, *MAPPING)
    assert local.observed_crossings.sum() == 1
    events.loc[1, "frame_id"] = 8379
    with pytest.raises(ValueError):
        windows(ticks, events, CLOCKS, *MAPPING)


@pytest.mark.parametrize("routes", [[ROUTE, ROUTE], [dict(ROUTE, evidence=" ")],
                                    [dict(ROUTE, to_zone="Z_E")], [dict(ROUTE, direction="IN")],
                                    [ROUTE, dict(ROUTE, camera_id="CAM02", line_id="F_CAM02_01")]])
def test_ambiguous_routes_are_rejected(routes):
    with pytest.raises(ValueError):
        layout(GEOMETRY, dict(REGISTRY, routes=routes))


@pytest.mark.parametrize("t", [1, 8378])
def test_unexpected_tick_or_coverage_is_rejected(t):
    owner, views, rule = scenario()
    with pytest.raises(ValueError):
        aggregate([(t, views)], [0 if t == 1 else t], CLOCKS, owner, rule, MAPPING[0])
