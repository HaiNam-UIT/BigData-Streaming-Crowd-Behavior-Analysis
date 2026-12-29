"""Small, deterministic tracks for Plaza G, independent of the video and labels."""
from dataclasses import replace

import pytest

from ai_service.virtual_line import VirtualLine
from workers.plaza_e import Hit, PlazaE, TARGET
from workers.plaza_focus import OFFSET
from workers.plaza_g import GroupFlow


def scene(shift=0):
    lines = [VirtualLine(TARGET, "CAM07", 433, 67, 432, 425, line_type="flow")]
    group = GroupFlow(lines)
    main = PlazaE(lines, 10)
    tracks = group.crop.tracks

    def box(t, x, y, top=20, width=20):
        return [t + shift, x, y, top, width, .85]

    tracks[OFFSET + 1] = [box(t, 433 + 4 * (37.75 - t), 82 if 39 <= t <= 42 else 94)
                          for t in range(36, 59)]
    tracks[OFFSET + 2] = [box(t, 433 + 6 * (36 - t), 96) for t in range(24, 59)]
    tracks[OFFSET + 3] = [box(t, 433 + 3.6 * (41 - t), 70 if t >= 36 else 105)
                          for t in range(23, 38)]
    tracks[OFFSET + 4] = [box(t, 433 + 6.2 * (39 - t), 105) for t in range(44, 59)]
    tracks[OFFSET + 5] = [box(t, 433, 140, top=65, width=60) for t in range(33, 53)]
    short = Hit(TARGET, OFFSET+1, "FORWARD", 38+shift, 40+shift, 432.9, 94, "D")
    other = replace(short, track=OFFSET+2, raw=36+shift, frame=38+shift)
    group.accepted.append(other)
    return group, short, main


@pytest.mark.parametrize("shift", [0, 12345])
def test_group_recovery_waits_and_keeps_f_history(shift):
    group, short, main = scene(shift)
    before = list(group.accepted)
    assert group.evidence(short) == "short"
    assert group.update(shift+58, [], main, []) == []
    extra = group.update(shift+59, [], main, [])
    assert [h.mode for h in extra] == ["group_short", "group_bridge"]
    assert [h.frame-shift for h in extra] == [40, 44]
    assert extra[1].other == OFFSET + 4
    assert group.accepted == before
    assert not group.recover(short, main, shift+59)[1]
    assert not group.update(shift+60, [], main, [], end=True)


@pytest.mark.parametrize("reason", ["no_cover", "gap", "ambiguous", "no_companion", "same_box",
                                    "wrong_way", "full_match", "pending", "missing_truncation"])
def test_no_group_when_evidence_is_incomplete(reason):
    group, short, main = scene()
    tracks = group.crop.tracks
    if reason == "no_cover":
        tracks.pop(OFFSET+5)
    elif reason == "gap":
        tracks[OFFSET+4].pop(0)
    elif reason == "ambiguous":
        tracks[OFFSET+6] = tracks[OFFSET+4].copy()
    elif reason == "no_companion":
        group.accepted.clear()
    elif reason == "same_box":
        tracks[OFFSET+2] = tracks[OFFSET+1].copy()
    elif reason == "wrong_way":
        for r in tracks[OFFSET+4]:
            r[1] = 866 - r[1]
    elif reason == "full_match":
        group.main.append(replace(short, frame=47, y=97, track=22))
    elif reason == "pending":
        main.check_endpoint.add(47)
    elif reason == "missing_truncation":
        tracks[OFFSET+3][-1][2] = 105
    assert not group.recover(short, main, 59)[1]


def test_early_flush_never_guesses():
    group, short, main = scene()
    group.evidence(short)
    assert not group.update(58, [], main, [], end=True)
    assert not group.short and group.group_stats["incomplete"] == 1


def test_bridge_pending_requires_a_possible_predecessor():
    group, short, main = scene()
    main.check_join[47].append(20)
    main.tracks[20] = [[t, 433+5*(44-t), 106, 22, 22, .85] for t in range(47, 60)]
    assert len(group.recover(short, main, 59)[1]) == 2
    assert main.check_join[47] == [20]
    main.tracks[21] = [[t, 433+5*(44-t), 106, 22, 22, .85] for t in range(26, 42)]
    assert not group.recover(short, main, 59)[1]
