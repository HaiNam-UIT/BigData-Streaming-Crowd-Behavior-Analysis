import numpy as np
import pandas as pd
import pytest
import yaml

from ai_service.preprocessing import ReplayTimeline
from ai_service.virtual_line import Zone
from evaluation.check_ground import held_out, location, match_points
from evaluation.project_plaza import frame_lookup, shared_ticks
from spatial.overlap import PlazaMap, areas, inside
from spatial.plaza import CAMERAS, ROOT


@pytest.fixture(scope="module")
def world():
    return PlazaMap(.1)


@pytest.mark.parametrize("name", CAMERAS)
def test_polygon_and_peers(world, name):
    poly = world.polygons[name]
    zone = Zone("test", name, poly)
    pts = np.vstack([poly, np.random.default_rng(6).uniform(0, [960, 540], (500, 2))])
    xy, valid, own, peers = world.project(name, pts)
    assert own.tolist() == [zone.contains(x, y) for x, y in pts]
    bit = 1 << CAMERAS.index(name)
    assert not (peers & bit).any()
    assert not peers[~(valid & own)].any()
    assert peers.any()
    np.testing.assert_allclose(world.cameras[name].to_image(xy[valid]), pts[valid], atol=.01)


def test_ground_masks(world):
    assert world.visible.shape == world.zones.shape == (120, 360)
    assert not (world.zones & ~world.visible).any()
    stats = areas(world.zones, world.step)
    assert sum(stats["multiplicity_m2"].values()) == pytest.approx(432)
    assert stats["shared_m2"] == pytest.approx(153.36, abs=1)
    assert stats["pairs_m2"]["CAM01-CAM03"] == pytest.approx(78.36, abs=1)
    assert stats["pairs_m2"]["CAM02-CAM04"] == 0
    assert len(stats["pairs_m2"]) == 21


def test_worker_keeps_identity_and_missing(world):
    frame = dict(site_id=world.site, session_id="live", camera_id="CAM01", tick=123,
                 frame_width=960, frame_height=540, frame_status="available",
                 tracks=[dict(track_id=7, bottom_center_xy=[675, 271]),
                         dict(track_id=9, bottom_center_xy=[340, 540])])
    projected = world.project_frame(frame)
    assert projected["session_id"] == "live" and projected["tick"] == 123
    assert "ground_xy_m" not in frame["tracks"][0]
    a, b = projected["tracks"]
    assert a["track_id"] == 7 and len(a["ground_xy_m"]) == 2
    assert b["ground_xy_m"] is None and b["zone_peers"] == []
    missing = dict(frame, frame_status="missing", tracks=[])
    assert world.project_frame(missing) == missing
    with pytest.raises(ValueError):
        world.project_frame(dict(frame, frame_status="missing"))
    with pytest.raises(ValueError):
        world.project_frame(dict(frame, frame_width=1920))


def test_aligned_lookup_gap():
    cfg = yaml.safe_load((ROOT/"producer/video_sources.yaml").read_text(encoding="utf8"))
    clock = ReplayTimeline.from_config(cfg["timeline"], "CAM07")
    lookup, missing = frame_lookup(clock, 20994)
    assert missing == [8378]
    assert lookup[8377] == 8377 and lookup[8390] == 8379
    assert (lookup[8378:8390] == -1).all()


def test_shared_ticks_not_track_pairs():
    frames = {"CAM01": pd.DataFrame(dict(tick=[1, 1, 2, 3], zone_peer_mask=[2, 2, 2, 4])),
              "CAM02": pd.DataFrame(dict(tick=[1, 3], zone_peer_mask=[1, 1]))}
    assert shared_ticks("CAM01", "CAM02", frames, 4) == 1


def test_new_landmarks():
    result = held_out()
    assert result["nearest_old_m"] > 1
    assert result["pairs"] == 34 and len(result["landmarks"]) == 22
    assert result["gap_m"]["p95"] < .23
    assert all(v["landmarks"] >= 5 for v in result["cameras"].values())


def test_labels_and_matching():
    assert location(0) == (-3, -9)
    assert location(481) == pytest.approx((-2.975, -8.975))
    for invalid in (-1, 480*1440):
        with pytest.raises(ValueError):
            location(invalid)
    assert match_points([], [[0, 0]], .5) == []
    assert match_points([[0, 0], [0, .1]], [[0, 0]], .5) == [0.]
    # The closest single match would block a second one.
    assert match_points([[0, 0], [.4, 0]], [[0, 0], [-.4, 0]], .5) == pytest.approx([.4, .4])
