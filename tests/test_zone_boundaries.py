"""The annotation guide includes feet on the polygon, including its vertices."""
import numpy as np
import pytest
import yaml

from ai_service.virtual_line import Zone, load_zones_from_dict
from spatial.overlap import inside
from spatial.plaza import CAMERAS, ROOT


def test_all_plaza_vertices_edges_and_adjacent_points():
    geometry = yaml.safe_load((ROOT / "configs/geometry.yaml").read_text(encoding="utf8"))
    zones = load_zones_from_dict(geometry)
    assert sorted(z.camera_id for z in zones) == list(CAMERAS)
    for zone in zones:
        polygon = np.asarray(zone.polygon)
        a, b = polygon, np.roll(polygon, -1, axis=0)
        mid = (a + b) / 2
        # Plaza's polygons are convex. Step towards/away from the interior.
        delta = (polygon.mean(axis=0) - mid) * 1e-6
        points = np.vstack((a, mid, a + (b-a)/3, mid + delta, mid - delta))
        expected = [True] * (4 * len(a)) + [False] * len(a)
        assert [zone.contains(*p) for p in points] == expected
        assert inside(points, zone.polygon).tolist() == expected


@pytest.mark.parametrize("reverse", [False, True])
def test_edges_stop_at_vertices_and_exclude_invalid_points(reverse):
    polygon = [(0, 0), (8, 0), (8, 4), (3, 4), (3, 7), (0, 7), (0, 0)]
    zone = Zone("Z", "C", tuple(reversed(polygon) if reverse else polygon))
    points = [(8, 2), (3, 4), (5, 4), (1, 7), (2, 5), (8, 6), (5, 5),
              (3, 8), (-1e-6, 0), (float("nan"), 2), (1, float("inf"))]
    expected = [True] * 5 + [False] * 6
    assert [zone.contains(*p) for p in points] == expected
    assert inside(points, zone.polygon).tolist() == expected
    assert inside([], zone.polygon).size == 0
