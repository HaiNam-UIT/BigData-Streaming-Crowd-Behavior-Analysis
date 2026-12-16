import numpy as np
import pandas as pd
import pytest
import yaml

from evaluation.collect_plaza_dense import available, measure, select
from evaluation.check_plaza_dense import check_rows
from spatial.plaza import ROOT


def test_common_exclusions_and_splits():
    allowed = available(pd.DataFrame(dict(tick=[3000, 3500], frames=[1, 600])))
    assert 2960 not in allowed and 3040 not in allowed
    assert 2959 in allowed and 3041 in allowed
    assert 3460 not in allowed and 4139 not in allowed and 4140 in allowed
    assert all(i not in allowed for i in (0, 1995, 8378, 8390, 10000, 19100))
    assert [allowed[i] for i in (3200, 6010, 7800)] == ["train", "test", "val"]


def test_intersection_over_smaller_box_and_tiny_fragments():
    a = np.asarray([[0, 0, 100, 100], [60, 0, 160, 100], [5, 5, 9, 10]])
    assert measure(a) == (.4, 1)
    assert measure(a[:1]) == (0., 0)


def test_temporal_selection_avoids_greedy_trap():
    pool = [dict(tick=t, score=s) for t, s in [(100, 4), (120, 6), (140, 4), (200, 1)]]
    assert [r["tick"] for r in select(pool, 2)] == [100, 140]
    with pytest.raises(ValueError):
        select(pool[:3], 3)


def test_duplicate_hash_is_rejected():
    cfg = yaml.safe_load((ROOT/"producer/video_sources.yaml").read_text(encoding="utf8"))
    rows = []
    for i in range(1, 8):
        for split, n in (("train", 28), ("val", 6), ("test", 6)):
            for j in range(n):
                rows.append(dict(camera=f"CAM{i:02d}", split=split, file=f"{i}-{split}-{j}",
                                 sha256="duplicate", tracks=12, pairs=2, overlap=.5))
    with pytest.raises(ValueError, match="repeated"):
        check_rows(pd.DataFrame(rows), pd.DataFrame(columns=["tick", "frames"]), cfg)
