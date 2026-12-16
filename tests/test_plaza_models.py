"""These tests do not need weights or the local Plaza videos."""
import pandas as pd
import pytest

from evaluation.benchmark_plaza_models import ranges
from evaluation.report_plaza_models import crossing, durations, occupancy


def test_spans_preserve_context_and_merge_overlap():
    photos = pd.DataFrame({"frame_id": [3, 655, 1200]})
    clips = pd.DataFrame({"frame_id": [40], "last_frame": [639]})
    assert ranges(photos, clips) == [(0, 656), (1164, 1201)]
    photos.loc[0, "frame_id"] = 2
    assert ranges(photos, clips) == [(0, 3), (4, 656), (1164, 1201)]


def test_counts_and_independent_review():
    rows = pd.DataFrame(dict(ground_truth_occupancy=[0, 2, 7], predicted=[1, 2, 5],
                             raw=[0, 2, 7], review=[1, 2, 5]))
    assert occupancy(rows) == dict(n=3, reference=9, predicted=8, mae=1, rmse=1.291,
                                   exact=1, under=1, over=1)
    assert occupancy(rows, "raw")["mae"] == occupancy(rows, gt="review")["mae"] == 0


def test_micro_f1_and_no_events():
    rows = pd.DataFrame(dict(TP=[5, 1], FP=[1, 0], FN=[1, 2]))
    assert crossing(rows) == dict(tp=6, fp=1, fn=3, precision=.8571, recall=.6667, f1=.75)
    assert crossing(rows * 0)["f1"] is None


def test_time_aggregates_and_incomplete_batches():
    rows = pd.DataFrame([dict(repeat=r, batch=b, elapsed_ms=100, frames=7, peak_mib=500.)
                         for r in (1, 2, 3) for b in range(30)])
    assert durations(rows) == dict(fps=70, p50_ms=100, p95_ms=100, peak_mib=500,
                                   fps_by_round=[70, 70, 70])
    with pytest.raises(ValueError):
        durations(rows.iloc[:-1])
    rows.loc[0, "batch"] = 1
    with pytest.raises(ValueError):
        durations(rows)
