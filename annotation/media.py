"""Generate browser-compatible previews without touching the MP4 sources."""
from pathlib import Path
import os
import subprocess
import tempfile

import imageio_ffmpeg

BASE = Path(__file__).resolve().parents[1]
DEFAULT = BASE / "data/own_data/plaza_01/session_001/annotations/gt_v1"
CACHE = BASE / "artifacts/runs/annotation_previews"


def preview(path):
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / f"{path.stem}_{path.stat().st_mtime_ns}.mp4"
    if not dest.exists():
        with tempfile.NamedTemporaryFile(dir=CACHE, suffix=".mp4", delete=False) as temp:
            pass
        try:
            subprocess.run([
                imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-i", str(path),
                "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                "-threads", "4", "-pix_fmt", "yuv420p", "-g", "10", "-movflags",
                "+faststart", temp.name,
            ], check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            os.replace(temp.name, dest)
        finally:
            Path(temp.name).unlink(missing_ok=True)
    return dest


if __name__ == "__main__":
    for file in sorted(DEFAULT.glob("videos/*/*.mp4")):
        print(preview(file).name, flush=True)
