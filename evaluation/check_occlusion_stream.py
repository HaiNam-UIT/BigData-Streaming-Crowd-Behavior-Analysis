"""Check event-time parity on the original camera spans without a Kafka broker."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pandas as pd

from evaluation.occlusion_tracks import CAMERAS, GT, ROOT, V7_MODELS, ranges, read_labels
from workers.camera_events import build_counters


def main():
    photos, clips, _ = read_labels(GT, 10000, final_photos=True)
    for model in V7_MODELS:
        scored = pd.read_csv(ROOT / model / "original_after.csv").dropna(subset=["pred_frame"])
        actual = Counter()
        for cam in CAMERAS:
            cl = clips[clips.camera_id == cam]
            ph = photos[photos.camera_id == cam]
            source_frames = set(f for c in cl.itertuples() for f in range(c.frame_id, c.last_frame+1))
            data = np.load(ROOT / model / f"{cam}.npy")
            for start, stop in ranges(ph, cl):
                if source_frames.isdisjoint(range(start, stop)):
                    continue
                tracks = defaultdict(list)
                for _, f, tid, x, y, top in data[data[:, 0] == start].tolist():
                    # Only x center, y bottom and box top are inputs to the counter.
                    tracks[int(f)].append(dict(track_id=int(tid), bottom_center_xy=[x, y],
                                               bbox_xyxy=[x, top, x, y]))
                clock = SimpleNamespace(epoch=datetime(2026, 1, 1, tzinfo=timezone.utc),
                                        fps=10, source_frame=lambda t: t)
                src = SimpleNamespace(clock=clock, camera_id=cam, zone_id=cl.zone_id.iloc[0])
                session = dict(site_id="PLAZA_01", session_id="session_001", start_tick=start, stop_tick=stop)
                worker = build_counters({cam: src}, session, {cam: (960, 540)}, {cam: 30})[cam]
                for f in range(start, stop):
                    row = dict(site_id=worker.site, session_id=worker.session, camera_id=cam,
                               tick=f, frame_id=f, timestamp=worker.stamp(f), frame_status="available",
                               detection_count=len(tracks[f]), tracks=tracks[f])
                    for topic, event in worker.update(row):
                        if topic == "zone-crossings" and event["frame_id"] in source_frames:
                            actual[cam, event["line_id"], event["direction"], event["frame_id"]] += 1
        expected = Counter(zip(scored.camera_id, scored.line_id, scored.direction, scored.pred_frame))
        if expected != actual:
            raise ValueError((model, expected - actual, actual - expected))
        print(model, actual.total(), "streaming events verified")


if __name__ == "__main__":
    main()
