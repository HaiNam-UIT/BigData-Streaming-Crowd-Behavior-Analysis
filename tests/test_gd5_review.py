import pandas as pd
import pytest

from evaluation.benchmark_gd5_review import decisions, report, summarize
from spatial.plaza import CAMERAS


def inputs():
    windows, reviews = [], []
    for cam in CAMERAS:
        for t in range(0, 21000, 300):
            reviews.append(dict(sample_id=f"{cam}_{t}", camera_id=cam, zone_id="z", video="file",
                                start_tick=t, stop_tick=min(t+300, 20900), context_frame=max(0, t-600),
                                start_frame=t, stop_frame=min(t+300, 20900), priority="test", reviewer="AI",
                                density_spike="no", gathering="no", counterflow="no"))
        for t in range(17400, 20900, 100):
            windows.append(dict(camera_id=cam, start_tick=t, zone_id="z", split="test", isolated=True,
                                status="scored", flag=t==20700, rule_active=False))
    reviews = pd.DataFrame(reviews)
    reviews.loc[reviews.sample_id.eq("CAM05_20700"), "density_spike"] = "uncertain"
    reviews.loc[reviews.sample_id.eq("CAM01_17400"), "gathering"] = "yes"
    events = pd.DataFrame([dict(camera_id="CAM01", sample_id="CAM01_17400", reviewer="AI",
                                start_tick=17500, stop_tick=17600, event_type="POSSIBLE_GATHERING")])
    edits = pd.DataFrame([dict(sample_id="CAM05_20700", start_tick=t, stop_tick=t+100, field="density_spike",
                               decision=label, reviewer="AI", reason="audit")
                          for t, label in [(20700, "uncertain"), (20800, "no")]])
    return pd.DataFrame(windows), reviews.copy(), reviews, events, edits


def test_recover_bins_without_imputing_unknowns():
    rows = decisions(*inputs())
    assert list(rows.loc[rows.target.eq("yes"), "start_tick"]) == [17500]
    with pytest.raises(ValueError):
        summarize(rows)
    result = report(rows)
    assert result["original"]["windows"] == 243
    assert result["reviewed"]["windows"] == 244
    assert result["reviewed"]["forest"]["fp"] == 6
    assert result["scenarios"]["yes"]["forest"]["tp"] == 1
    assert result["scenarios"]["no"]["forest"]["fp"] == 7


def test_reject_missing_decisions_and_duplicate_bins():
    windows, template, labels, events, edits = inputs()
    with pytest.raises(ValueError, match="Missing review"):
        decisions(windows, template, labels, events, edits.iloc[1:])
    with pytest.raises(ValueError, match="245"):
        decisions(pd.concat([windows, windows.iloc[:1]]), template, labels, events, edits)
    with pytest.raises(ValueError, match="Inconsistent"):
        decisions(windows, template, labels, events.iloc[:0], edits)
