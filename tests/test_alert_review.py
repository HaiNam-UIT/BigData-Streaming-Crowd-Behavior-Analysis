"""Consistency of the checked-in GD5.3 video audit and its source clock."""
import pandas as pd
import pytest

from ai_service.config import load_yaml
from ai_service.preprocessing import ReplayTimeline
from spatial.plaza import ROOT


def test_video_review_preserves_original_ids_and_clock():
    original = pd.read_csv(ROOT / "docs/gd5-3-alerts.csv")
    review = pd.read_csv(ROOT / "docs/gd5-3-review.csv")
    pd.testing.assert_frame_equal(review[original.columns], original)
    assert review.number.tolist() == list(range(1, 57))
    assert review.alert_id.is_unique and review.note.notna().all()
    assert set(review.loc[~review.v7_time, "number"]) == {17, 30, 41, 50}
    stable = review.y11 & review.v7_time & review.y11_time & review.number.ne(34)
    assert (stable == review.status.eq("ổn định")).all()
    assert review.loc[review.number.eq(34), "status"].item() == "nghi báo lại"


@pytest.mark.parametrize("filename,cam_key,end_key", [
    ("gd5-3-review.csv", "camera_id", "emitted_tick"),
    ("gd5-3-candidates.csv", "camera", "end"),
])
def test_video_source_ranges(filename, cam_key, end_key):
    cfg = load_yaml(ROOT / "producer/video_sources.yaml")
    rows = pd.read_csv(ROOT / "docs" / filename)
    for _, r in rows.iterrows():
        clock = ReplayTimeline.from_config(cfg["timeline"], r[cam_key])
        end = r[end_key]
        assert clock.source_frame(end-100) == r.frame_start
        assert clock.source_frame(end-1)+1 == r.frame_stop
        assert r.time == f"{end//600:02d}:{end//10%60:02d}"


def test_extra_review_kept_separate():
    extra = pd.read_csv(ROOT / "docs/gd5-3-candidates.csv")
    assert extra.id.is_unique and extra.note.notna().all()
    assert extra.priority.value_counts().to_dict() == {
        "dịch 5 giây": 29, "giờ cắt": 4, "khác mô hình": 3, "mất lịch sử": 4}
    assert set(extra.loc[extra.priority.eq("giờ cắt"), "id"]) == {"X07", "X08", "X24", "X28"}
