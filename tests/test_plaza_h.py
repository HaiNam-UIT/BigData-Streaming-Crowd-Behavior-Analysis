"""Independent synthetic groups for the optional 640 CAM07 zoom pass."""
from dataclasses import replace

import numpy as np
import pytest

from ai_service.virtual_line import VirtualLine
from workers.plaza_e import Hit, PlazaE, TARGET
from workers.plaza_h import ZoomFlow, ZOOM_OFFSET


def fixture(shift=0, sign=1):
    lines = [VirtualLine(TARGET, "CAM07", 433, 67, 432, 425, line_type="flow")]
    main = PlazaE(lines, 10)
    samples = {}
    calls = []

    def detect(t, left, image):
        calls.append(t)
        return samples[t]

    group = ZoomFlow(lines, detect)
    source = np.zeros((540, 960, 3), dtype=np.uint8)
    for f in range(-12, 13):
        t = shift + f
        group.remember(t, source)
        samples[t] = [[t, 433-sign*5*(f-lag), 74 if abs(f-lag) <= 2 else 94, 20, 16, .8]
                      for lag in (-2, 0, 2)]
        for j in range(2):
            group.crop.tracks[j+1].append(samples[t][j].copy())
        group.crop.tracks[3].append([t, 432, 135, 58, 51, .9])
    one = Hit(TARGET, 1, "FORWARD" if sign > 0 else "REVERSE", shift-2, shift+1, 433, 94, "D")
    pair = [one, replace(one, track=2, raw=shift, frame=shift+3)]
    group.accepted.extend(pair)
    return group, pair, main, samples, calls


@pytest.mark.parametrize("shift,sign", [(0,1), (2800,1), (6700,-1)])
def test_confirm_third_only_from_separate_boxes(shift, sign):
    g, pair, main, _, calls = fixture(shift, sign)
    log = {}
    status, h = g.verify(shift+22, pair, main, log)
    assert status == "added"
    assert h.track > ZOOM_OFFSET and h.mode == "zoom" and h.direction == pair[0].direction
    assert shift+2 <= h.raw <= h.frame <= shift+7 and shift+22-h.frame <= 19
    assert len(calls) <= 25 and len(log["triplets"]) >= 4
    assert g.accepted == pair
    g.zoomed.append(h)
    assert g.verify(shift+22, pair, main, {})[1] is None


@pytest.mark.parametrize("case", ["pair_only", "duplicate", "outside", "one_side", "no_screen",
                                 "reverse", "late", "main", "pending", "partial", "four"])
def test_uncertain_or_duplicate_zoom_rejected(case):
    g, pair, main, samples, _ = fixture()
    t = 22
    if case == "pair_only":
        for boxes in samples.values():
            boxes.pop()
    elif case == "duplicate":
        for boxes in samples.values():
            boxes[-1] = boxes[-2].copy()
    elif case == "outside":
        for boxes in samples.values():
            boxes[-1][2] = 80
    elif case == "one_side":
        for i, boxes in samples.items():
            if i > 0:
                boxes.pop()
    elif case == "no_screen":
        del g.crop.tracks[3]
    elif case == "reverse":
        for boxes in samples.values():
            boxes[-1][1] = 866 - boxes[-1][1]
    elif case == "late":
        t += 10
    elif case == "main":
        g.main.append(replace(pair[1], track=8, frame=5))
    elif case == "pending":
        main.check_endpoint.add(5)
    elif case == "partial":
        g.history.clear()
    elif case == "four":
        for boxes in samples.values():
            boxes.append(boxes[1].copy())
    assert g.verify(t, pair, main, {})[1] is None


def test_no_extra_gpu_when_no_new_focus_hit():
    g, _, main, _, calls = fixture()
    assert not g.update(22, [], main, [])
    assert not calls


def test_pixel_cache_owns_memory_and_has_a_bound():
    g, _, _, _, _ = fixture()
    frame = np.zeros((540, 960, 3), np.uint8)
    for t in range(30,100):
        g.remember(t, frame)
    g.remember(100, None)
    frame[:] = 255
    assert len(g.history) == 43 and g.history[-1][0] == 99
    assert g.history[-1][1].shape == (128, 214, 3)
    assert not g.history[-1][1].any()
    with pytest.raises(ValueError):
        g.remember(101, frame[:, :123])
