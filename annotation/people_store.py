"""YOLO draft and human review storage, with strict separation of accepted labels."""
import csv
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from threading import Lock
from datetime import datetime, timezone
from uuid import uuid4

W, H = 1920, 1080


def manifest(root):
    with (root/"manifest.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    keys = set()
    for r in rows:
        key = f'{r["camera"]}_t{int(r["tick"]):05d}_f{int(r["frame"]):05d}'
        if (not re.fullmatch(r"CAM0[1-7]", r["camera"]) or r["split"] not in ("train", "val", "test")
                or r["file"] != f'images/{r["split"]}/{key}.jpg' or key in keys
                or not re.fullmatch("[a-f0-9]{64}", r["sha256"])):
            raise ValueError("Invalid dataset manifest")
        keys.add(key)
    if not rows:
        raise ValueError("Empty dataset")
    return rows


def encode(boxes):
    lines = []
    for rect in boxes:
        if len(rect) != 4 or not all(type(v) in (float, int) and math.isfinite(v) for v in rect):
            raise ValueError("Tọa độ không hợp lệ")
        x, y, u, v = rect
        if not (0 <= x < u <= W and 0 <= y < v <= H and u-x >= 2 and v-y >= 2):
            raise ValueError("Hộp quá nhỏ hoặc vượt khỏi ảnh")
        lines.append(f"0 {(x+u)/(2*W):.9f} {(y+v)/(2*H):.9f} {(u-x)/W:.9f} {(v-y)/H:.9f}\n")
    if len(lines) != len(set(lines)):
        raise ValueError("Có hai hộp trùng nhau hoàn toàn")
    return "".join(lines)


class Conflict(Exception):
    pass


def atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    tmp.write_bytes(content.encode("utf8"))
    tmp.replace(path)


class People:
    def __init__(self, root):
        self.root = Path(root)
        self.lock = Lock()
        self.rows = {Path(r["file"]).stem: r for r in manifest(self.root)}
        ai = self.root/"ai_drafts"
        index = json.loads((ai/"index.json").read_text(encoding="utf8"))
        self.ai = index["proposals"]
        if (self.rows.keys() != self.ai.keys() or
                index["manifest"] != sha256((self.root/"manifest.csv").read_bytes()).hexdigest()):
            raise ValueError("Drafts do not match manifest")
        for key, r in self.rows.items():
            target = ai/"labels"/r["split"]/(key+".txt")
            if encode([b["xyxy"] for b in self.ai[key]]) != target.read_text(encoding="utf8"):
                raise ValueError(f"Modified AI draft for {key}")

    def paths(self, key):
        row = self.rows[key]
        return (self.root/"review"/(key+".json"), self.root/"labels"/row["split"]/(key+".txt"))

    def image(self, key):
        row = self.rows[key]
        data = (self.root/row["file"]).read_bytes()
        if sha256(data).hexdigest() != row["sha256"]:
            raise ValueError(f"Ảnh đã thay đổi: {key}")
        return data

    def current(self, key):
        state, target = self.paths(key)
        if state.exists():
            doc = json.loads(state.read_text(encoding="utf8"))
            if doc["sha256"] != self.rows[key]["sha256"]:
                raise Conflict("Ảnh gốc đã đổi, cần đối chiếu bản lưu.")
        else:
            doc = dict(revision=0, reviewer="", note="", status="new",
                       boxes=[b["xyxy"] for b in self.ai[key]])
        if target.exists():
            if (doc["status"] != "approved" or
                    target.read_text(encoding="utf8") != encode(doc["boxes"])):
                raise Conflict("Nhãn đã được sửa bên ngoài. Kiểm tra tệp " + target.name)
        elif doc["status"] == "approved":
            raise Conflict("Không tìm thấy nhãn đã duyệt " + target.name)
        return doc

    def listing(self):
        with self.lock:
            result = []
            for key, row in self.rows.items():
                try:
                    doc = self.current(key)
                    status, n = doc["status"], len(doc["boxes"])
                except Conflict:
                    status, n = "conflict", 0
                result.append(dict(key=key, camera=row["camera"], split=row["split"],
                                   tick=int(row["tick"]), frame=int(row["frame"]),
                                   status=status, count=n))
            return result

    def save(self, key, revision, boxes, status, reviewer, note):
        if status not in ("draft", "approved", "flagged"):
            raise ValueError("Trạng thái không hợp lệ")
        if status == "approved" and (not boxes or not reviewer.strip()):
            raise ValueError("Cần tên người duyệt và ít nhất một hộp cho ảnh đông người.")
        if len(boxes) > 500 or len(reviewer) > 80 or len(note) > 1000:
            raise ValueError("Dữ liệu quá dài")
        text = encode(boxes)
        with self.lock:
            old = self.current(key)
            if old["revision"] != revision:
                raise Conflict("Ảnh đã được lưu ở cửa sổ khác. Tải lại trước khi sửa.")
            if status == "approved":
                self.image(key)
            state, target = self.paths(key)
            if state.exists():
                atomic(self.root/"review"/"history"/key/f"{revision}.json",
                       json.dumps(old, ensure_ascii=False))
            doc = dict(revision=revision+1, reviewer=reviewer.strip(), note=note, status=status,
                       boxes=boxes, sha256=self.rows[key]["sha256"],
                       saved_at=datetime.now(timezone.utc).isoformat())
            if status == "approved":
                atomic(target, text)
            elif old["status"] == "approved":
                target.unlink()
            try:
                atomic(state, json.dumps(doc, ensure_ascii=False))
            except OSError:
                if old["status"] == "approved":
                    atomic(target, encode(old["boxes"]))
                elif status == "approved":
                    target.unlink(missing_ok=True)
                raise
            return doc
