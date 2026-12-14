import json
import numpy as np
import pytest

from evaluation.check_plaza_calibration import check_landmarks
from spatial.plaza import CAMERAS, ROOT, Camera, load_config, on_grid


@pytest.mark.parametrize("name", CAMERAS)
def test_landmarks_preserve_scale_and_invert_lens(name):
    cfg = load_config()
    cam = Camera(cfg["cameras"][name])
    source = Camera(cfg["cameras"][name], (1920, 1080))
    pts = np.array([m[name] for m in cfg["landmarks"].values() if name in m])
    world = cam.to_ground(pts)
    assert on_grid(world).all()
    assert 1 < cam.center[2] < 4
    np.testing.assert_allclose(source.to_ground(2 * pts), world, atol=1e-6)
    np.testing.assert_allclose(cam.to_image(world), pts, atol=1e-4)
    np.testing.assert_allclose(cam.H @ cam.inverse, np.eye(3), atol=1e-8)


def test_unusable_or_outside_points_are_not_clamped_to_ground():
    params = load_config()["cameras"]["CAM01"]
    cam = Camera(params)
    assert np.isnan(cam.to_ground([[480, 5], [-1, 100], [960, 150], [5, 540], [np.nan, 0]])).all()
    assert np.isnan(cam.to_image([[9, -8], [np.nan, 1], [200, 200]])).all()
    assert cam.to_ground([]).shape == (0, 2)
    assert on_grid([[-3, -9], [9, 1], [2, 27], [np.nan, 1]]).tolist() == [True, False, False, False]
    with pytest.raises(ValueError):
        Camera(params, (640, 480))
    with pytest.raises(ValueError):
        Camera(dict(params, t_cm=[0, 0, 0]))


def test_published_map_matches_observations():
    cfg = load_config()
    report = check_landmarks(cfg)
    saved = json.loads((ROOT / "docs/gd4-1.json").read_text(encoding="utf8"))
    assert len(report["landmarks"]) == 25 and report["pairs"] == 47
    assert report["gap_m"] == saved["gap_m"]
    assert report["landmarks"] == saved["landmarks"]
    for name in CAMERAS:
        np.testing.assert_allclose(report["cameras"][name]["ideal_px_to_ground"],
                                   saved["cameras"][name]["ideal_px_to_ground"])
        assert report["cameras"][name]["landmarks"] >= 7
    assert report["gap_m"]["max"] < .16
    cfg["landmarks"]["P01"] = {"CAM02": [555, 149]}
    with pytest.raises(ValueError, match="two known views"):
        check_landmarks(cfg)
