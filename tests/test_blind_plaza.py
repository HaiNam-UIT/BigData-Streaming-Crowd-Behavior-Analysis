import pandas as pd
import pytest

from annotation.blind import prepare
from annotation.store import Sheet, CLIPS, EVENTS, PHOTOS
from evaluation.blind_plaza import crossings
from evaluation.compare_readings import compare, read_human


def test_blind_mode_keeps_original_and_review_separate(tmp_path):
    (tmp_path / "geometry.yaml").write_text(
        "lines:\n- {camera_id: C, line_type: boundary, line_id: L}\n"
        "- {camera_id: C, line_type: flow, line_id: F}\n", encoding="utf-8")
    (tmp_path / "manifest.csv").write_text(
        "file,camera_id,zone_id,frame_id,tick,timestamp,last_frame,frames\n"
        "i.jpg,C,Z,42,40,4,42,1\nv.mp4,C,Z,52,50,5,651,600\n", encoding="utf-8")
    (tmp_path / PHOTOS).write_text("private original", encoding="utf-8")
    root = prepare(tmp_path)
    p = Sheet(root, PHOTOS)
    assert p.rows[0]["ground_truth_occupancy"] == ""
    assert Sheet(root, EVENTS).rows == []
    assert Sheet(root, CLIPS).rows[0]["reviewed"] == ""
    with pytest.raises(ValueError):
        read_human(root)
    p.rows[0].update(ground_truth_occupancy="0", reviewer="R")
    p.save()
    c = Sheet(root, CLIPS)
    c.rows[0].update(reviewed="yes", reviewer="R")
    c.save()
    photos, clips, events = read_human(prepare(tmp_path))
    assert photos["count"].tolist() == [0]
    assert clips.frames.tolist() == [600]
    assert events.empty
    assert (tmp_path / PHOTOS).read_text(encoding="utf-8") == "private original"


def test_second_counter_rejects_outer_segment_and_long_gap():
    line = dict(x1=0, y1=0, x2=100, y2=0, inside_side="negative", line_type="flow")
    pts = [(0, 1, 50, 5), (1, 1, 50, 0), (2, 1, 50, -5), (3, 2, 1, 10),
           (4, 2, 1, -10), (8, 1, 50, 5)]
    assert list(crossings(pts, line, .05)) == [(1, 1, "FORWARD")]


def test_pairing_readings_preserves_duplicates_and_zero_clips():
    photos = pd.DataFrame([dict(file="i", camera_id="C", frame_id=2, ground_truth_occupancy=0)])
    counts = photos.rename(columns={"ground_truth_occupancy": "count"})
    clips = pd.DataFrame([dict(file=name, camera_id="C", frame_id=start, last_frame=start+599,
                               boundary_id="L", flow_id="F", split="test", frames=600)
                          for name, start in (("a", 10), ("b", 610))])
    events = pd.DataFrame([dict(file="a", camera_id="C", frame_id=20, clip_frame=10,
                                line_id="L", direction="IN")]*2)
    pairs, totals, details = compare(photos, clips, events, counts, clips, events.iloc[:1])
    assert pairs.difference.tolist() == [0]
    assert totals.matched.tolist() == [1, 0]
    assert totals.first_only.tolist() == [1, 0]
    assert details.result.tolist() == ["matched", "first_only"]
    with pytest.raises(ValueError):
        compare(photos, clips, events, counts, clips.iloc[:1], events)
    with pytest.raises(ValueError):
        compare(photos, clips, events, counts, clips, events.assign(clip_frame=1))
