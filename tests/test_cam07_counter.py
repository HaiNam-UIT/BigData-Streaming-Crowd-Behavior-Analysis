"""CAM07 endpoint and occlusion regressions at 10 FPS."""
from dataclasses import replace

import pytest

from ai_service.virtual_line import CrossingTracker, LineCountingConfig, VirtualLine

FLOW = VirtualLine("F", "CAM07", 50, 0, 50, 100, line_type="flow")
BOUNDARY = VirtualLine("B", "CAM07", 0, 100, 100, 100)
CFG = LineCountingConfig(fps=10, min_dwell_seconds=.3, cooldown_seconds=1, occlusion_ratio=.2,
                         endpoint_consensus_lines=("F",), opposing_motion_lines=("B",))


def run(line, points, cfg=CFG):
    state = CrossingTracker(line, cfg)
    events = []
    for tick, (x, y, top) in enumerate(points):
        event = state.update(tick, x, y, "", "P", "S", 1, top=top)
        if event:
            events.append((event.frame_id, event.direction))
    return events


@pytest.mark.parametrize("reverse", [True, False])
def test_edge_jitter_requires_outside_evidence_but_keeps_nearby_real_walks(reverse):
    x = [65, 60, 55, 45, 40, 35, 30]
    if reverse:
        x = [100-v for v in x]
    direction = "REVERSE" if reverse else "FORWARD"
    unstable = list(zip(x, [2, 2, 7, 7, 7, 2, 1], [None]*7))
    assert run(FLOW, unstable) == []
    assert run(replace(FLOW, line_id="other"), unstable) == [(3, direction)]
    for y in (6, 94):
        assert run(FLOW, [(v, y, None) for v in x]) == [(3, direction)]
    tiny = list(zip(x, [4.8, 4.8, 6, 6, 6, 4.8, 4.8], [None]*7))
    assert run(FLOW, tiny) == [(3, direction)]


def test_endpoint_decision_is_frozen_before_delayed_confirmation():
    points = list(zip([65, 60, 55, 49, 48, 47, 47, 47, 45, 44],
                      [2, 2, 7, 7, 7, 2, 1, 20, 20, 20], [None]*10))
    assert run(FLOW, points) == []
    assert run(FLOW, points, replace(CFG, endpoint_consensus_lines=())) == [(3, "FORWARD")]


def test_resize_in_opposite_direction_does_not_consume_cooldown():
    points = [(20, 90, 45), (25, 94, 40), (30, 121, 36), (35, 121, 32),
              (40, 121, 30), (45, 116, 27), (50, 95, 20), (55, 90, 15),
              (60, 85, 10), (65, 80, 5)]
    assert run(BOUNDARY, points) == [(6, "OUT")]
    assert run(BOUNDARY, points, replace(CFG, opposing_motion_lines=())) == [(2, "IN")]
    assert run(BOUNDARY, [(x, y, None) for x, y, _ in points]) == [(2, "IN")]
    assert run(BOUNDARY, [(x, y, y-60) for x, y, _ in points]) == [(2, "IN")]
