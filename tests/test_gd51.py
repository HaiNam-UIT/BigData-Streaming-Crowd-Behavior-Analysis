"""GD5.1 split boundaries, delayed confirmations and missing observations."""
import numpy as np
import pandas as pd
import pytest

from spatial.plaza import CAMERAS
from training.prepare_gd51 import prepare
from training.temporal import line_features, sequences, zone_features


def timeline(cameras=CAMERAS[:2]):
    rows = []
    for cam in cameras:
        for i in range(100):
            value = np.nan if i == 30 else float(i)
            rows.append((cam, cam, i*100, (i+1)*100, i != 30, value, value))
    return pd.DataFrame(rows, columns=["owner_camera", "zone_id", "start_tick", "stop_tick",
                                       "complete", "occupancy", "peak"])


def zones():
    return zone_features(timeline(), dict.fromkeys(CAMERAS, 2))


def test_split_resets_history_and_preserves_zero():
    frame = zones()
    cam = frame[frame.camera_id == CAMERAS[0]].set_index("start_tick")
    assert cam.loc[0, "occupancy"] == 0
    assert np.isnan(cam.loc[3000, "occupancy"])
    assert cam.loc[3100, "density_m2"] == 15.5
    assert cam.loc[[3100, 3600, 6000, 8000], "lag_1m"].isna().all()
    assert cam.loc[[3500, 6400, 8400], "mean_1m"].isna().all()
    assert cam.loc[3600, "mean_1m"] == 33.5
    index, x, future = sequences(frame, "zones")
    assert len(index) == 2 * (19 + 18 + 9 + 9)
    assert not ((index.history_start_tick <= 3000) & (index.target_stop_tick > 3000)).any()
    assert index.loc[index.split == "val", "target_start_tick"].min() == 6600
    np.testing.assert_array_equal(x[0, :, 0], np.arange(6))
    np.testing.assert_array_equal(future[0], np.arange(6, 12))
    assert index.mean_occupancy.iloc[0] == 8.5
    assert sequences(frame, "zones", history=30)[0].empty


def test_reject_broken_clock_or_unknown_area():
    frame = timeline()
    for bad in (frame.iloc[1:], pd.concat([frame, frame.iloc[:1]]),
                frame.assign(session_id=frame.start_tick >= 3000)):
        with pytest.raises(ValueError, match="timeline"):
            zone_features(bad, dict.fromkeys(CAMERAS, 2))
    with pytest.raises(ValueError, match="zone"):
        zone_features(frame, {})


def test_delayed_crossing_inputs_and_targets():
    frame = zones()
    cam = CAMERAS[0]
    events = pd.DataFrame([(cam, 5899, 5902, "FORWARD"), (cam, 5999, 6002, "REVERSE"),
                           (cam, 2899, 3100, "IN")],
                          columns=["camera_id", "tick", "confirmed_tick", "direction"])
    lines = frame[["camera_id", "start_tick"]].merge(
        pd.DataFrame({"direction": ["FORWARD", "REVERSE"]}), how="cross")
    lines["line_type"] = "flow"
    lines["crossings"] = ((lines.camera_id == cam) &
                          (((lines.start_tick == 5800) & (lines.direction == "FORWARD")) |
                           ((lines.start_tick == 5900) & (lines.direction == "REVERSE")))).astype(int)
    flow, stats = line_features(frame, lines, events)
    assert stats["excluded_inputs"] == 2 and stats["unsafe_target_bins"] == 1
    local = flow[flow.camera_id == cam].set_index("start_tick")
    assert local.loc[5800, "target_flow"] == 1 and local.loc[5800, "FORWARD"] == 0
    assert local.loc[5900, "FORWARD"] == 1 and np.isnan(local.loc[5900, "target_flow"])
    assert local.loc[6000, "REVERSE"] == 0 and local.loc[3100, "IN"] == 0
    idx, _, _ = sequences(flow, "lines")
    assert idx.loc[idx.target_stop_tick == 6000, "camera_id"].tolist() == [CAMERAS[1]]
    with pytest.raises(ValueError, match="confirmation"):
        line_features(frame, lines, events.assign(confirmed_tick=events.tick-1))


def test_export_scales_from_train_only(tmp_path):
    frame = timeline(CAMERAS)
    frame.loc[frame.start_tick >= 6000, ["occupancy", "peak"]] = 900
    stats = prepare(zone_features(frame, dict.fromkeys(CAMERAS, 2)), "zones", tmp_path)
    values = np.delete(np.arange(60), 30)
    assert stats["train_mean"][0] == pytest.approx(values.mean())
    assert stats["train_scale"][0] == pytest.approx(values.std())
    with np.load(tmp_path / "zones_1m_test.npz") as saved:
        np.testing.assert_allclose(saved["X_scaled"][:, :, 0], (900-values.mean())/values.std())
        np.testing.assert_array_equal(saved["y"], 900)
