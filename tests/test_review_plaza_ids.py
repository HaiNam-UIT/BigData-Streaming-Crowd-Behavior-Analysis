import numpy as np
import pytest

from evaluation.review_plaza_ids import diagnose


def test_close_point_can_be_assigned_to_a_neighbour():
    ref = np.array([[0., 0.], [.45, 0.]])
    ids = np.array([86, 92])
    pts = np.array([[.4, 0.]])
    assert diagnose(pts, ref, ids, 0, {1: 0}) == ("occupied", "92")
    with pytest.raises(ValueError):
        diagnose(pts, ref, ids, 1, {1: 0})


@pytest.mark.parametrize("dist,reason", [(.51, "nearby"), (1., "nearby"), (1.01, "absent_1m")])
def test_nearest_retained_point(dist, reason):
    assert diagnose(np.array([[dist, 0.]]), np.zeros((1, 2)), [86], 0, {}) == (reason, "")
    assert diagnose(np.empty((0, 2)), np.zeros((1, 2)), [86], 0, {}) == ("absent_1m", "")
