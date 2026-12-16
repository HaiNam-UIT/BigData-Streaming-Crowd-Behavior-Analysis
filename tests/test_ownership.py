from types import SimpleNamespace

import numpy as np
import pytest

from evaluation.check_ownership import fit, score
from spatial.ownership import Ownership
from spatial.plaza import CAMERAS


def example():
    zones = np.zeros((240, 720), np.uint8)
    zones[0, :3] = [1, 3, 2]
    return SimpleNamespace(step=.05, zones=zones)


def test_grid_exclusive_and_invalid():
    world = example()
    owner = Ownership(world, CAMERAS)
    assert owner.grid[0, :4].tolist() == [1, 1, 2, 0]
    assert Ownership(world, reversed(CAMERAS)).grid[0, :4].tolist() == [1, 2, 2, 0]
    pts = [[-3, -9], [-2.99, -8.94], [-3, -8.88], [9, 0], [0, 27], [np.nan, 0]]
    assert owner.lookup(pts).tolist() == [1, 1, 2, 0, 0, 0]
    assert owner.lookup([]).size == 0
    with pytest.raises(ValueError):
        Ownership(world, CAMERAS[:-1] + ("CAM01",))


def test_extra_views_and_missing_owner():
    ref = np.array([[-2.99, -8.94]])
    seen = {cam: np.array([i < 2]) for i, cam in enumerate(CAMERAS)}
    pts = {c: ref[seen[c]] for c in CAMERAS}
    samples = [(ref, seen, pts)]
    order, _ = fit(samples)
    assert order == list(CAMERAS)
    owner = Ownership(example(), order)
    assert score(samples)["extra_views"] == 1
    assert score(samples, owner)["count_mae"] == 0
    assert score(samples, owner)["extra_views"] == 0
    pts["CAM01"] = ref[:0]
    assert score(samples, owner)["recall"] == 0
    assert score(samples)["recall"] == 1
