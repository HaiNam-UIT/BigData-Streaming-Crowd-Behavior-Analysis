"""Track cached V7 detections once per source frame, with independent camera state."""
import argparse
import csv
from dataclasses import fields
from datetime import datetime, timedelta
import json
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

import numpy as np

from ai_service.app import DetectionRow, _bbox_row
from ai_service.config import load_yaml
from evaluation.benchmark_gd1_v7 import digest
from evaluation.full_v7 import CAMERAS, MODEL, OPTIONS, OUT, ROOT, SOURCE, video_info


def track(cam, data, meta, dest, config, tracker):
    from ultralytics.engine.results import Boxes

    n = meta["frames"]
    indices, counts, boxes = data["indices"], data["sizes"], data["boxes"]
    if (not np.array_equal(indices, np.arange(n)) or counts.shape != (n,) or
            (counts < 0).any() or boxes.shape != (counts.sum(), 6) or not np.isfinite(boxes).all()):
        raise ValueError("Unexpected detector frames or boxes")
    base = dict(site_id=config["site_id"], session_id=config["session_id"], camera_id=cam, zone_id=None,
                frame_width=960, frame_height=540, detector=MODEL.stem, tracker="bytetrack.yaml")
    epoch = datetime.fromisoformat(config["timeline"]["epoch"])
    offset = rows = empty = 0
    ids = set()
    with dest.open("w", newline="", encoding="utf8") as stream:
        writer = csv.writer(stream)
        writer.writerow([f.name for f in fields(DetectionRow)])
        for frame, size in enumerate(counts.tolist()):
            base.update(frame_id=frame, timestamp=(epoch + timedelta(seconds=frame / 10)).isoformat())
            tracks = tracker.update(Boxes(boxes[offset:offset+size], (540, 960)))
            offset += size
            empty += int(len(tracks) == 0)
            if tracker.frame_id != frame+1 or len(tracks) > size:
                raise ValueError(f"Tracker mismatch at {cam} {frame}")
            for x1, y1, x2, y2, tid, score, _, _ in tracks.tolist():
                box = max(0., x1), max(0., y1), min(960., x2), min(540., y2)
                if not (box[0] < box[2] and box[1] < box[3] and 0 < score <= 1):
                    raise ValueError((cam, frame, box, score))
                writer.writerow(vars(_bbox_row(base, box, score, int(tid))).values())
                ids.add(int(tid))
                rows += 1
    return dict(camera=cam, detections=rows, track_ids=len(ids), empty_frames=empty)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cameras", nargs="+", choices=CAMERAS, default=CAMERAS)
    args = parser.parse_args()
    from ultralytics.trackers.byte_tracker import BYTETracker
    from ultralytics.utils.checks import check_yaml

    tracker_file = Path(check_yaml("bytetrack.yaml"))
    tracker_sha = digest(tracker_file)
    expected = json.loads((ROOT / "docs/gd4-3-residual.json").read_bytes())["sha256"]
    cfg = load_yaml(SOURCE)
    cache = OUT / "detections"
    info = json.loads((cache / "manifest.json").read_bytes())
    if (tracker_sha != "395701d947a749179dee3e327b1181b730c4ca98e7cac5a2ab05280aae573b8b"
            or info["videos"] != video_info() or info["options"] != OPTIONS
            or info["sha256"] != digest(MODEL) or info["sha256"] != expected):
        raise ValueError("Wrong tracker, video input or V7 configuration")
    for cam in args.cameras:
        source = info["videos"][cam]
        meta = json.loads((cache / f"{cam}.json").read_bytes())
        src = cache / f"{cam}.npz"
        if meta["sha256"] != digest(src) or meta["frames"] != source["frames"]:
            raise ValueError(f"Invalid cache for {cam}")
        folder = OUT / "tracks" / cam
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / "tracking_results.csv"
        done = folder / "run_metadata.json"
        if done.exists() and dest.exists():
            old = json.loads(done.read_bytes())
            if (old["cache_sha256"] == meta["sha256"] and old["tracks_sha256"] == digest(dest)
                    and old["tracker_sha256"] == tracker_sha and old["source_sha256"] == digest(SOURCE)):
                print(cam, "verified tracks", flush=True)
                continue
        print("Tracking", cam, flush=True)
        start = perf_counter()
        tracker = BYTETracker(SimpleNamespace(**load_yaml(tracker_file)))
        with np.load(src) as data:
            stats = track(cam, data, source, dest, cfg, tracker)
        result = dict(source=source["path"], frames=source["frames"], stats=stats,
                      info=dict(total_frames=source["frames"], source_fps=10),
                      tracker_sha256=tracker_sha, source_sha256=digest(SOURCE),
                      model_sha256=expected, cache_sha256=meta["sha256"], tracks_sha256=digest(dest),
                      tracking_seconds=round(perf_counter()-start, 3))
        done.write_text(json.dumps(result, indent=2), encoding="utf8")
        print(cam, stats, result["tracking_seconds"], flush=True)


if __name__ == "__main__":
    main()
