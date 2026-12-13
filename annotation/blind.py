"""Create a second, initially blank set of sheets without loading the original answers."""
import csv
from pathlib import Path

import yaml

from annotation.store import CLIPS, EVENTS, PHOTOS

SHARED = ["file", "camera_id", "zone_id", "frame_id", "tick", "timestamp"]
COLUMNS = {
    PHOTOS: SHARED + ["ground_truth_occupancy", "reviewer", "notes"],
    CLIPS: SHARED + ["last_frame", "boundary_id", "flow_id", "reviewed", "reviewer", "notes"],
    EVENTS: ["file", "camera_id", "clip_frame", "frame_id", "tick", "line_id",
             "direction", "reviewer", "notes"],
}


def prepare(root: Path) -> Path:
    destination = root / "independent_review"
    if all((destination / name).is_file() for name in COLUMNS):
        return destination
    geometry = yaml.safe_load((root / "geometry.yaml").read_text(encoding="utf-8"))
    lines = {(line["camera_id"], line["line_type"]): line["line_id"] for line in geometry["lines"]}
    rows = {name: [] for name in COLUMNS}
    with (root / "manifest.csv").open(encoding="utf-8-sig", newline="") as source:
        for item in csv.DictReader(source):
            row = {field: item[field] for field in SHARED}
            if int(item["frames"]) == 1:
                rows[PHOTOS].append(row)
            else:
                cam = item["camera_id"]
                row.update(last_frame=item["last_frame"], boundary_id=lines[cam, "boundary"],
                           flow_id=lines[cam, "flow"])
                rows[CLIPS].append(row)
    destination.mkdir(exist_ok=True)
    for name, fields in COLUMNS.items():
        path = destination / name
        if not path.exists():
            with path.open("x", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows[name])
    return destination
