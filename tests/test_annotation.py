import pytest

from annotation.store import Sheet, crossing


def test_csv_zero_unlabeled_and_stale_write(tmp_path):
    path = tmp_path / "labels.csv"
    path.write_bytes(b"file,count,notes\na,,\nb,,\n")
    original = path.read_bytes()
    sheet = Sheet(tmp_path, path.name)
    other = Sheet(tmp_path, path.name)
    sheet.rows[0].update(count="0", notes="trống, rõ")
    sheet.save()
    assert Sheet(tmp_path, path.name).rows == sheet.rows
    assert (tmp_path / "backups/labels.csv.bak").read_bytes() == original
    with pytest.raises(ValueError):
        other.save()


@pytest.mark.parametrize("direction,line", [
    ("IN", "red"), ("OUT", "red"), ("FORWARD", "gold"), ("REVERSE", "gold"),
])
def test_crossing_source_vs_tick(direction, line):
    clip = dict(camera_id="CAM07", file="test.mp4", frame_id="19111", tick="19100",
                last_frame="19710", boundary_id="red", flow_id="gold")
    event = crossing(clip, 599, direction, "A")
    assert (event["frame_id"], event["tick"], event["line_id"]) == (19710, 19699, line)
    for bad in (-1, 600):
        with pytest.raises(ValueError):
            crossing(clip, bad, direction, "A")
