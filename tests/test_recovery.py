from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from evaluation.check_recovery import replay, subset_counts
from spatial.ownership import Ownership
from spatial.plaza import CAMERAS
from spatial.recovery import PAIR, PRIMARY, SECONDARY, Recovery


def scenario():
    grid = np.full((240, 720), PAIR, dtype=np.uint8)
    grid[100:, :] = 1 | PAIR
    grid[:10, :] = 2
    order = ("CAM01", PRIMARY, SECONDARY, "CAM03", "CAM04", "CAM05", "CAM07")
    owner = Ownership(SimpleNamespace(step=.05, zones=grid), order)
    pts = {c: np.empty((0, 2)) for c in CAMERAS}
    pts[SECONDARY] = np.array([[0., 0.]])
    return owner, pts, Recovery((.2, -.3))


def test_recovers_once_without_changing_input():
    owner, pts, rule = scenario()
    before = pts[SECONDARY].copy()
    fused, extra = rule.fuse(owner, pts, {0: before}, 5)
    np.testing.assert_allclose(extra, [[.2, -.3]])
    np.testing.assert_equal(pts[SECONDARY], before)
    assert sum(map(len, fused.values())) == 1
    pts[PRIMARY] = np.array([[.4, -.2]])
    assert not len(rule.fuse(owner, pts, {0: before}, 5)[1])


def test_strict_region_and_all_views_veto():
    owner, pts, rule = scenario()
    pts[SECONDARY] = np.array([[1.6, 0.], [2.5, 0.], [-2.9, 0.]])
    pts["CAM01"] = np.array([[2.2, -.3]])
    fused, extra = rule.fuse(owner, pts, {0: pts[SECONDARY]}, 5)
    assert not len(extra)
    assert len(fused[SECONDARY]) == 1
    assert len(fused["CAM01"]) == 1
    pts["CAM01"] = np.empty((0, 2))
    pts[SECONDARY] = np.array([[1.95, 0.]])
    assert not len(rule.fuse(owner, pts, {0: pts[SECONDARY]}, 5)[1])


def test_history_lag_speed_and_duplicate_guards():
    owner, pts, rule = scenario()
    for history in ({}, {1: pts[SECONDARY]}, {0: np.array([[1.2, 0.]])}):
        assert not len(rule.fuse(owner, pts, history, 5)[1])
    pts[SECONDARY] = np.array([[0., 0.], [.05, 0.], [0., 1.]])
    assert len(rule.fuse(owner, pts, {0: np.array([[0., .4]])}, 5)[1]) == 1
    assert len(rule.fuse(owner, pts, {0: pts[SECONDARY]}, 5)[1]) == 2
    with pytest.raises(ValueError):
        Recovery((np.nan, 0.))


def test_missing_view_stays_unknown(tmp_path):
    owner, pts, rule = scenario()
    missing = dict(pts)
    del missing[PRIMARY]
    with pytest.raises(ValueError):
        rule.fuse(owner, missing, {0: pts[SECONDARY]}, 5)
    path = tmp_path / "replay.parquet"
    summary = replay([(0, pts), (5, pts), (6, missing)], owner, rule, path)
    assert summary["incomplete"] == [6] and summary["added"] == 1
    assert pd.isna(pd.read_parquet(path).iloc[2]["after"])


def test_overlap_metric_uses_global_assignment():
    _, pts, _ = scenario()
    seen = {c: np.array([True, c != PRIMARY]) for c in CAMERAS}
    truth = np.array([[.25, .1], [0., 0.]])
    stats = subset_counts([(truth, seen, pts)], .5)
    assert stats["reference"] == 1 and stats["missed"] == 1
