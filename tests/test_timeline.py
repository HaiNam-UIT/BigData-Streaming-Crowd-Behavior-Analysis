from pathlib import Path

import pytest
import yaml

from ai_service.preprocessing import ReplayTimeline


def test_plaza_shared_clock():
    source = Path(__file__).resolve().parents[1] / "producer/video_sources.yaml"
    cfg = yaml.safe_load(source.read_text(encoding="utf8"))
    for cam in cfg["cameras"]:
        name = cam["camera_id"]
        clock = ReplayTimeline.from_config(cfg["timeline"], name)
        frames = [clock.source_frame(t) for t in range(clock.ticks)]
        valid = [f for f in frames if f is not None]
        assert sorted(set(valid)) == valid
        assert len(valid) == 20983 - (name == "CAM07")
        assert clock.source_frame(-1) is clock.source_frame(20983) is None
        if name == "CAM07":
            assert frames[8377:8381] == [8377, None, 8390, 8391]
            assert frames[-1] == 20993
        else:
            assert frames[0] == {"CAM03": 2, "CAM04": 3}.get(name, 0)


def test_reject_duplicate_ticks():
    cfg = dict(epoch="1970-01-01T00:00:00+00:00", fps=10, ticks=20,
               segments={"cam": [[0, 10, 0], [12, 23, 3]]})
    with pytest.raises(ValueError):
        ReplayTimeline.from_config(cfg, "cam")
