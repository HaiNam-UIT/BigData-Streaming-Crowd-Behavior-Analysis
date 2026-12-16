"""CSV labels for the Plaza annotation set. One Streamlit server per dataset."""
import csv
import hashlib
import io
import os
from pathlib import Path
import tempfile
from threading import RLock

PHOTOS = "zone_occupancy_gt.csv"
CLIPS = "clip_review.csv"
EVENTS = "line_crossing_gt.csv"
LOCK = RLock()


class Sheet:
    def __init__(self, folder, name):
        self.path = Path(folder) / name
        raw = self.path.read_bytes()
        self.version = hashlib.sha256(raw).hexdigest()
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
        self.fields = reader.fieldnames
        self.rows = list(reader)
        if not self.fields or any(None in row or None in row.values() for row in self.rows):
            raise ValueError(f"CSV sai cấu trúc: {self.path.name}")

    def save(self):
        buf = io.StringIO(newline="")
        writer = csv.DictWriter(buf, fieldnames=self.fields)
        writer.writeheader()
        writer.writerows(self.rows)
        data = buf.getvalue().encode("utf-8-sig")
        with LOCK:
            old = self.path.read_bytes()
            if hashlib.sha256(old).hexdigest() != self.version:
                raise ValueError("CSV đã thay đổi ở cửa sổ khác. Tải lại trước khi sửa.")
            if old == data:
                return
            backup = self.path.parent / "backups"
            backup.mkdir(exist_ok=True)
            (backup / (self.path.name + ".bak")).write_bytes(old)
            with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as tmp:
                tmp.write(data)
            try:
                os.replace(tmp.name, self.path)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
            self.version = hashlib.sha256(data).hexdigest()


def crossing(clip, frame, direction, reviewer, notes=""):
    if type(frame) is not int or not 0 <= frame <= int(clip["last_frame"]) - int(clip["frame_id"]):
        raise ValueError("Frame ngoài phạm vi clip")
    if direction not in ("IN", "OUT", "FORWARD", "REVERSE"):
        raise ValueError("Hướng không hợp lệ")
    return dict(file=clip["file"], camera_id=clip["camera_id"], clip_frame=frame,
                frame_id=int(clip["frame_id"]) + frame, tick=int(clip["tick"]) + frame,
                line_id=clip["boundary_id" if direction in ("IN", "OUT") else "flow_id"],
                direction=direction, reviewer=reviewer.strip(), notes=notes.strip())
