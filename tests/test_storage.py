from datetime import timezone
import json
from unittest.mock import patch

import pyarrow.parquet as pq
import pytest

from storage.repository import WINDOW, digest_of, parse_time, read_batch, write_parquet


def window():
    row = dict.fromkeys(WINDOW.names)
    row.update(site_id="PLAZA_01", session_id="demo", camera_id="CAM01", zone_id="Z_E",
               window_start="1970-01-01T00:01:00Z", window_end="1970-01-01T00:02:00Z",
               lines=[dict(line_id="F", edge_id=None, count=1)], metrics=[], snapshots=[],
               hits=[dict(line_type="flow", direction="FORWARD", line_id="F", edge_id=None,
                          timestamp="1970-01-01T00:01:20Z", track_id=1, frame_id=800, x=10.1, y=11)])
    return row


def batch(path, rows):
    (path / "_SUCCESS").touch()
    (path / "part-0.json").write_text("\n".join(map(json.dumps, rows)))
    return read_batch(path, "PLAZA_01", "demo", 7)


def test_round_trip_and_null_zone_on_flow(tmp_path):
    windows, records = batch(tmp_path, [window()])
    assert records["hits"][0][8] is None
    assert windows[0]["zone_id"] == "Z_E" and windows[0]["batch_id"] == 7
    target = tmp_path / "test.parquet"
    write_parquet(target, windows)
    assert pq.read_table(target).to_pylist() == windows
    assert windows[0]["window_start"].tzinfo == timezone.utc


def test_source_order_independent_digest(tmp_path):
    row = window()
    row["hits"].append(dict(row["hits"][0], track_id=2))
    initial = digest_of(*batch(tmp_path, [row]))
    row["hits"].reverse()
    assert initial == digest_of(*batch(tmp_path, [row]))
    row["hits"][0]["x"] = 22
    assert initial != digest_of(*batch(tmp_path, [row]))


def test_bad_batch(tmp_path):
    with pytest.raises(ValueError, match="Incomplete"):
        read_batch(tmp_path, "PLAZA_01", "demo", 1)
    with pytest.raises(ValueError, match="Duplicate"):
        batch(tmp_path, [window(), window()])
    with pytest.raises(ValueError, match="Mixed"):
        batch(tmp_path, [dict(window(), session_id="other")])


def test_failed_replace_preserves_published_file(tmp_path):
    rows, _ = batch(tmp_path, [window()])
    path = tmp_path / "batch.parquet"
    write_parquet(path, rows)
    with patch("storage.repository.os.replace", side_effect=OSError("busy")), pytest.raises(OSError):
        write_parquet(path, [dict(rows[0], occupancy=99)])
    assert pq.read_table(path).to_pylist() == rows
    assert not list(tmp_path.glob("*.tmp"))


def test_naive_time_rejected():
    with pytest.raises(ValueError, match="timezone"):
        parse_time("1970-01-01T00:01:00")
