"""Verify IN and OUT against the polygon, independently of the configured side."""
from pathlib import Path

import pytest
import yaml

from ai_service.virtual_line import load_lines_from_dict, load_zones_from_dict


@pytest.mark.parametrize("camera", [f"CAM{i:02}" for i in range(1, 8)])
def test_plaza_boundary_points_into_zone(camera):
    path = Path(__file__).resolve().parents[1] / "configs/geometry.yaml"
    geometry = yaml.safe_load(path.read_text(encoding="utf-8"))
    line, = [l for l in load_lines_from_dict(geometry)
             if l.camera_id == camera and l.line_type == "boundary"]
    zone, = [z for z in load_zones_from_dict(geometry)
             if z.camera_id == camera and z.zone_id == line.zone_id]
    dx, dy = line.x2 - line.x1, line.y2 - line.y1
    margin = geometry["line_counting"]["margin_ratio"]
    # Probe both sides 10 px from the red line to allow for hand-drawn edges.
    for i in range(91):
        t = margin + (1 - 2 * margin) * i / 90
        x, y = line.x1 + dx * t, line.y1 + dy * t
        nx, ny = -10 * dy / line.length, 10 * dx / line.length
        p, q = (x + nx, y + ny), (x - nx, y - ny)
        assert zone.contains(*p) != zone.contains(*q), (camera, t)
        inside, outside = (p, q) if zone.contains(*p) else (q, p)
        assert line.crosses(outside, inside) == 1, (camera, t)
        assert line.crosses(inside, outside) == -1, (camera, t)
