import numpy as np
import pandas as pd
import pytest

from evaluation.full_v7 import MODEL
from evaluation.plaza_crossings import tracked_points
from evaluation.verify_full_v7 import check_empty_frames, compare_cache, compare_history, quality


def test_detector_subset_checks_each_frame_including_empty_frames(tmp_path):
    data = np.arange(18).reshape(3, 6)
    full, part = tmp_path / "full.npz", tmp_path / "part.npz"
    np.savez(full, boxes=data, sizes=[1, 1, 0, 1], indices=np.arange(4))
    np.savez(part, boxes=data[1:], sizes=[1, 0, 1], indices=[1, 2, 3])
    assert compare_cache(full, part) == dict(samples=3, boxes=2, changed_counts=0, exact=True)
    np.savez(part, boxes=data[1:] + 1, sizes=[1, 0, 1], indices=[1, 2, 3])
    assert not compare_cache(full, part)["exact"]
    np.savez(part, boxes=data[1:], sizes=[0, 1, 1], indices=[1, 2, 3])
    assert compare_cache(full, part)["changed_counts"] == 2
    np.savez(part, boxes=data[1:], sizes=[1, 1], indices=[1, 1])
    with pytest.raises(ValueError):
        compare_cache(full, part)


def test_explicit_detector_required_to_use_v7_tracks(tmp_path):
    from ai_service.preprocessing import ReplayTimeline
    from datetime import datetime, timezone

    path = tmp_path / "tracking_results.csv"
    geometry = dict(site_id="plaza", session_id="session")
    clock = ReplayTimeline(datetime(1970, 1, 1, tzinfo=timezone.utc), 10, 3, ((2, 5, 2),))
    rows = [dict(**geometry, camera_id="CAM03", frame_id=t, track_id=14, bottom_center_x=42,
                 bottom_center_y=51, bbox_y1=15, detector=MODEL.stem, tracker="bytetrack.yaml",
                 frame_width=960, frame_height=540) for t in (0, 2, 4)]
    pd.DataFrame(rows).to_csv(path, index=False)
    args = (path, "CAM03", clock, geometry, dict(source_rows=3, aligned=2))
    assert [r[1] for r in tracked_points(*args, detector=MODEL.stem)] == [0, 2]
    with pytest.raises(ValueError):
        list(tracked_points(*args))


def test_metrics_count_all_labels_and_handle_no_crossings():
    photos = pd.DataFrame(dict(predicted=[0, 2], ground_truth_occupancy=[0, 1]))
    events = pd.DataFrame(dict(result=["TP", "FN", "FN", "FP"]))
    score = quality(photos, events)
    assert (score["mae"], score["rmse"], score["f1"]) == (.5, .70711, .4)
    assert quality(photos, events.iloc[:0])["f1"] is None


def test_history_counts_same_frame_multiplicity(tmp_path):
    photos = pd.DataFrame([dict(camera_id="CAM02", tick=9, frame_id=9, split="test",
                                ground_truth_occupancy=1, predicted=1)])
    row = dict(camera_id="CAM02", line_id="L_N_01", direction="IN", split="test",
               result="FP", gt_frame=np.nan, pred_frame=5)
    current = pd.DataFrame([row, row])
    report = compare_history(photos, current, photos.assign(predicted=2), current.iloc[:1], tmp_path)
    assert report == dict(changed_photos=1, only_full=1, only_short=0)
    assert pd.read_csv(tmp_path / "changed_matches.csv").history.tolist() == ["full"]


def test_empty_tracks_distinguish_gaps_from_valid_frames(tmp_path):
    from ai_service.preprocessing import ReplayTimeline
    from datetime import datetime, timezone

    clock = ReplayTimeline(datetime(1970, 1, 1, tzinfo=timezone.utc), 10, 4, ((0, 1, 0), (3, 5, 1)))
    data, cache = tmp_path / "points.parquet", tmp_path / "raw.npz"
    pd.DataFrame({"tick": [0, 0]}).to_parquet(data)
    np.savez(cache, sizes=[2, 0, 0, 1, 0])
    meta = dict(missing_ticks=[1], empty_ticks=2, in_zone=1, zone_on_grid=1)
    summary = check_empty_frames("CAM07", clock, data, cache, meta)
    assert summary["missing"] == [1] and summary["empty_tracks"] == 2
    assert summary["no_detections"] == summary["detections_without_track"] == 1
    with pytest.raises(ValueError):
        check_empty_frames("CAM07", clock, data, cache, dict(meta, missing_ticks=[]))
