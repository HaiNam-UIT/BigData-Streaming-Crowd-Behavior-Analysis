from types import SimpleNamespace

import pandas as pd
import pytest
import yaml

from evaluation.evaluate_plaza import (
    compare_clip, load_geometry, match_frames, read_labels, split_samples, summarize,
)


def test_evaluation_keeps_annotation_geometry(tmp_path):
    source = tmp_path / "snapshot.yaml"
    candidate = tmp_path / "config.yaml"
    geo = dict(site_id="P", session_id="S", lines=[], zones=[],
               line_counting=dict(margin_ratio=.05, min_dwell_seconds=.5))
    source.write_text(yaml.safe_dump(geo), encoding="utf-8")
    geo["line_counting"]["min_dwell_seconds"] = .3
    candidate.write_text(yaml.safe_dump(geo), encoding="utf-8")
    assert load_geometry(source, None)["line_counting"]["min_dwell_seconds"] == .5
    assert load_geometry(source, candidate)["line_counting"]["min_dwell_seconds"] == .3
    geo["line_counting"]["margin_ratio"] = 0
    candidate.write_text(yaml.safe_dump(geo), encoding="utf-8")
    with pytest.raises(ValueError, match="đoạn đo"):
        load_geometry(source, candidate)
    geo["lines"] = [{"x1": 10}]
    candidate.write_text(yaml.safe_dump(geo), encoding="utf-8")
    with pytest.raises(ValueError, match="lines"):
        load_geometry(source, candidate)


def test_simultaneous_crossings_and_inclusive_tolerance():
    assert list(match_frames([100, 100, 110], [115, 95, 116], 5)) == [
        ("TP", 100, 95), ("FN", 100, None), ("TP", 110, 115), ("FP", None, 116)]
    assert list(match_frames([6, 8], [4, 6], 2)) == [("TP", 6, 4), ("TP", 8, 6)]
    with pytest.raises(ValueError):
        list(match_frames([], [], -1))


def test_split_synchronized_ticks():
    samples = pd.DataFrame(dict(tick=[400, 1000, 1000], frames=[600, 1, 600],
                                frame_id=[411, 1000, 1011]))
    assert split_samples(samples, 1000).tolist() == ["calibration", "test", "test"]
    with pytest.raises(ValueError):
        split_samples(samples, 999)


def test_clip_limits_wrong_direction_and_empty_labels():
    clip = SimpleNamespace(file="a", frame_id=30, last_frame=629, camera_id="CAM01",
                           boundary_id="red", flow_id="yellow", split="test")

    def event(frame, direction="IN", cam="CAM01"):
        return SimpleNamespace(frame_id=frame, direction=direction, camera_id=cam, line_id="red")

    events = [event(29), event(30), event(629), event(630), event(30, cam="CAM02")]
    assert [r["result"] for r in compare_clip(clip, [], events, 5)] == ["FP", "FP"]
    rows = list(compare_clip(clip, [event(30, "OUT"), event(629)], events, 5))
    assert sorted(r["result"] for r in rows) == ["FN", "FP", "TP"]


def test_micro_scores_include_zero_clips_and_zero_occupancy():
    photos = pd.DataFrame(dict(split=["test"] * 2, camera_id=["a", "b"],
                               predicted=[0, 3], ground_truth_occupancy=[0, 1]))
    clips = photos.assign(file=["one", "two"])
    matches = pd.DataFrame(dict(file=["one"] * 3, line_type=["flow"] * 3,
                                result=["TP", "FP", "FP"]))
    occ, cross = summarize(photos, clips, matches)
    assert occ.iloc[0].MAE == 1
    assert occ.iloc[0].RMSE == pytest.approx(2 ** 0.5)
    assert cross.iloc[0].clips == 2
    assert cross.iloc[0].F1 == 0.5
    assert cross[cross.camera_id == "b"].F1.isna().all()


def test_final_photos_are_explicit_and_cannot_replace_clip_labels(tmp_path):
    records = []
    for camera in range(1, 8):
        for length, ticks in [(1, range(0, 3000, 100)), (600, (0, 1000, 2000))]:
            for tick in ticks:
                records.append(dict(camera_id=f"CAM{camera:02}", zone_id="z", source="demo",
                                    file=f"{camera}_{length}_{tick}", tick=tick, fps=10,
                                    frame_id=tick, last_frame=tick + length - 1, frames=length))
    manifest = pd.DataFrame(records)
    manifest.to_csv(tmp_path / "manifest.csv", index=False)
    photos = manifest[manifest.frames == 1].assign(ground_truth_occupancy=1)
    photos.to_csv(tmp_path / "zone_occupancy_gt.csv", index=False)
    clips = manifest[manifest.frames == 600].assign(reviewed="yes", reviewer="original")
    clips.to_csv(tmp_path / "clip_review.csv", index=False)
    (tmp_path / "line_crossing_gt.csv").write_text("file,line_id,direction\n", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        read_labels(tmp_path, 2000, final_photos=True)
    final = tmp_path / "final"
    final.mkdir()
    photos.assign(ground_truth_occupancy=2).to_csv(final / "zone_occupancy_gt.csv", index=False)
    clips.assign(reviewer="other").to_csv(final / "clip_review.csv", index=False)
    old, _, _ = read_labels(tmp_path, 2000)
    new, same_clips, _ = read_labels(tmp_path, 2000, final_photos=True)
    assert old.ground_truth_occupancy.eq(1).all()
    assert new.ground_truth_occupancy.eq(2).all()
    assert same_clips.reviewer.eq("original").all()
