from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from evaluation.audit_overlap import audit
from evaluation.check_recovery import replay, subset_counts
from spatial.ownership import Ownership
from spatial.plaza import CAMERAS
from spatial.recovery import PAIR, PRIMARY, SECONDARY, OverlapRecovery, Recovery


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


@pytest.mark.parametrize("camera,x", [(PRIMARY, 0), ("CAM01", 3)])
def test_refine_one_to_one_without_inflating_occupancy(camera, x):
    owner, pts, _ = scenario()
    pts[SECONDARY] = np.array([[x, 0]])
    pts[camera] = np.array([[x, 0], [x, 1]])
    rule = OverlapRecovery((.4, 0.))
    fused, extra = rule.fuse(owner, pts, {0: pts[SECONDARY]}, 5)
    assert not len(extra)
    np.testing.assert_allclose(fused[camera], [[x+.26, 0.], [x, 1.]])
    np.testing.assert_equal(pts[camera], [[x, 0], [x, 1]])
    assert sum(map(len, fused.values())) == 2


def test_boundary_adjustment_cannot_add_an_already_retained_source():
    owner, pts, _ = scenario()
    pts[SECONDARY] = np.array([[-2.6, 0.]])
    rule = OverlapRecovery((.2, 0.))
    fused, extra = rule.fuse(owner, pts, {0: pts[SECONDARY]}, 5)
    assert not len(extra)
    np.testing.assert_allclose(fused[SECONDARY], [[-2.46, 0.]])
    pts[PRIMARY] = np.array([[-2.4, 0.]])
    fused, _ = rule.fuse(owner, pts, {}, 5)
    np.testing.assert_equal(fused[SECONDARY], pts[SECONDARY])


def test_support_consumed_even_when_refinement_vetoed():
    owner, pts, _ = scenario()
    pts[SECONDARY] = np.array([[1.2, 0.]])
    pts[PRIMARY] = np.array([[1.98, 0.]])
    pts["CAM01"] = np.array([[2.05, .1]])
    rule = OverlapRecovery((0., 0.))
    fused, extra = rule.fuse(owner, pts, {0: pts[SECONDARY]}, 5)
    assert not len(extra)
    np.testing.assert_equal(fused[PRIMARY], pts[PRIMARY])


def test_recovery_needs_confirmation_for_new_occupancy():
    owner, pts, _ = scenario()
    rule = OverlapRecovery((0., 0.))
    assert not len(rule.fuse(owner, pts, {}, 5)[1])
    prev = {0: np.array([[1.1, 0.]])}
    assert len(rule.fuse(owner, pts, prev, 5)[1]) == 1
    assert not len(rule.fuse(owner, pts, prev, 6)[1])
    del pts["CAM07"]
    with pytest.raises(ValueError):
        rule.fuse(owner, pts, prev, 5)


def test_audit_distinguishes_gains_from_losses_without_count_change():
    owner, pts, _ = scenario()
    rule = OverlapRecovery((0., 0.))
    pts[PRIMARY] = np.array([[.75, 0.]])
    seen = {c: np.array([c in (PRIMARY, SECONDARY)]) for c in CAMERAS}
    ticks = [(0, (np.array([[.0, 0.]]), seen, pts)),
             (5, (np.array([[.9, 0.]]), seen, pts))]
    labels = {t: [{"personID": t+10}] for t, _ in ticks}
    summary, misses, losses = audit(ticks, owner, rule, labels)
    assert summary["transitions"] == {"pair_gain": 1, "pair_loss": 1}
    assert summary["count_error"] == {"same": 2}
    assert misses[0]["reason"] == "near_retained" and misses[0]["recovered"]
    assert losses[0]["person_id"] == 15
