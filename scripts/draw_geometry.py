"""Công cụ click chuột để vẽ zone polygon + virtual line, xuất ra configs/geometry.yaml.

Cách dùng:
    .\\.venv\\Scripts\\python.exe scripts\\draw_geometry.py --camera CAM01

Điều khiển (cửa sổ OpenCV):
    Chuột trái  : thêm điểm (khi đang vẽ shape mới)
    Chuột phải  : xoá điểm cuối
    z           : đổi mode  ZONE <-> LINE
    f           : chọn boundary hoặc flow cho line mới
    c           : CHỐT shape đang vẽ vào danh sách (giữ cửa sổ mở)
    r           : reset điểm của shape đang vẽ
    x           : XOÁ shape cuối đã chốt (undo commit)
    i           : đảo inside_side của line
    s           : LƯU file (giữ cửa sổ mở)
    q / ESC     : lưu (nếu có thay đổi) và thoát

Hành vi quan trọng:
    - Khi mở, script ĐỌC shape hiện có của camera từ geometry.yaml và hiển thị lên.
      -> Không bị hiểu nhầm là đã mất dữ liệu.
    - Khi lưu, chỉ THAY THẾ shape của camera đang mở; camera khác giữ nguyên.
    - Cảnh báo nếu phát hiện 2 line gần trùng nhau (đếm sẽ bị lặp).

Toạ độ lưu theo pixel của FRAME GỐC (đã resize theo configs/app.yaml),
không phụ thuộc kích thước cửa sổ hiển thị.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import cv2
import numpy as np
import yaml

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        pass

REPO_ROOT = Path(__file__).resolve().parent.parent
GEOMETRY_PATH = REPO_ROOT / "configs" / "geometry.yaml"

# Tên zone theo topology thật (mũi tên Bắc = cạnh trên ảnh)
CAMERA_ZONE = {
    "CAM01": "Z_E",    # Đông
    "CAM02": "Z_N",    # Bắc
    "CAM03": "Z_NE",   # Bắc-Đông
    "CAM04": "Z_S",    # Nam
    "CAM05": "Z_W",    # Tây
    "CAM06": "Z_SW",   # Tây-Nam
    "CAM07": "Z_SE",   # Đông-Nam
}

COL_ZONE = (60, 180, 60)
COL_LINE = (60, 60, 220)
COL_FLOW = (0, 215, 255)
HUD_HEIGHT = 96
COL_POINT = (0, 220, 255)
COL_TEXT = (255, 255, 255)
COL_HUD = (0, 0, 0)
COL_WARN = (0, 80, 255)


class Drawer:
    def __init__(self, frame: np.ndarray, camera_id: str, display_scale: float = 1.0) -> None:
        self.base = frame.copy()
        self.camera_id = camera_id
        self.canvas = frame.copy()
        self.mode = "ZONE"
        self.line_type = "boundary"
        self.points: list[tuple[int, int]] = []
        self.zones: list[dict] = []
        self.lines: list[dict] = []
        self.inside_side = "positive"
        self.display_scale = max(1e-6, display_scale)
        self.frame_h, self.frame_w = frame.shape[:2]
        self.dirty = False
        self.warnings: list[str] = []
        self._next_ids()

    def _next_ids(self) -> None:
        zs = [int(z["zone_id"].rsplit("_", 1)[-1]) for z in self.zones
              if z["zone_id"].rsplit("_", 1)[-1].isdigit()]
        ls = [int(ln["line_id"].rsplit("_", 1)[-1]) for ln in self.lines
              if ln["line_id"].rsplit("_", 1)[-1].isdigit()]
        self.zone_seq = (max(zs) + 1) if zs else 1
        self.line_seq = (max(ls) + 1) if ls else 1

    # ------------------------------------------------------------------ load
    def load_existing(self) -> int:
        """Đọc shape hiện có của camera này từ geometry.yaml."""
        if not GEOMETRY_PATH.exists():
            return 0
        try:
            data = yaml.safe_load(GEOMETRY_PATH.read_text(encoding="utf-8")) or {}
        except Exception as exc:
            print(f"Không đọc được geometry: {exc}")
            return 0

        self.zones = [z for z in (data.get("zones") or []) if z.get("camera_id") == self.camera_id]
        self.lines = [ln for ln in (data.get("lines") or []) if ln.get("camera_id") == self.camera_id]
        boundary = next((ln for ln in self.lines if ln.get("line_type", "boundary") == "boundary"), {})
        self.inside_side = boundary.get("inside_side", "positive")
        self._next_ids()

        print(f"Đã nạp {len(self.zones)} zone và {len(self.lines)} line của {self.camera_id} từ file.")
        for z in self.zones:
            print(f"  zone {z['zone_id']}: {len(z['polygon'])} đỉnh")
        for ln in self.lines:
            print(f"  line {ln['line_id']}: ({ln['x1']},{ln['y1']})->({ln['x2']},{ln['y2']})")
        self.warnings = self._check_duplicate_lines()
        for w in self.warnings:
            print(f"  [WARN] {w}")
        return len(self.zones) + len(self.lines)

    # ------------------------------------------------------------------ validate
    def _check_duplicate_lines(self, tol: float = 12.0) -> list[str]:
        """Phát hiện 2 line gần như trùng (đếm sẽ bị lặp)."""
        out: list[str] = []
        for i in range(len(self.lines)):
            for j in range(i + 1, len(self.lines)):
                a, b = self.lines[i], self.lines[j]
                d1 = math.hypot(a["x1"] - b["x1"], a["y1"] - b["y1"])
                d2 = math.hypot(a["x2"] - b["x2"], a["y2"] - b["y2"])
                d3 = math.hypot(a["x1"] - b["x2"], a["y1"] - b["y2"])
                d4 = math.hypot(a["x2"] - b["x1"], a["y2"] - b["y1"])
                if min(d1 + d2, d3 + d4) < tol * 2:
                    out.append(
                        f"{a['line_id']} gần trùng {b['line_id']} (<{tol:.0f}px). "
                        f"Bấm 'x' để xoá line thừa."
                    )
        return out

    # ------------------------------------------------------------------ render
    def _arrow_normal(self, p1, p2, length: int = 90) -> None:
        if len(self.points) < 2:
            return
        mx = (p1[0] + p2[0]) // 2
        my = (p1[1] + p2[1]) // 2
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        norm = max(1.0, (dx * dx + dy * dy) ** 0.5)
        nx, ny = -dy / norm, dx / norm
        if self.inside_side == "negative":
            nx, ny = -nx, -ny
        tip = (int(mx + nx * length), int(my + ny * length))
        cv2.arrowedLine(self.canvas, (mx, my), tip, (0, 255, 255), 2, tipLength=0.25)
        cv2.putText(self.canvas, "IN" if self.line_type == "boundary" else "FWD", (tip[0] + 4, tip[1]),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1, cv2.LINE_AA)

    def render(self) -> np.ndarray:
        self.canvas = self.base.copy()

        for z in self.zones:
            pts = np.array(z["polygon"], dtype=np.int32)
            cv2.polylines(self.canvas, [pts], True, COL_ZONE, 2)
            for p in z["polygon"]:
                cv2.circle(self.canvas, (int(p[0]), int(p[1])), 4, COL_ZONE, -1)
            cx, cy = pts.mean(axis=0).astype(int)
            cv2.putText(self.canvas, z["zone_id"], (int(cx) - 40, int(cy)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, COL_ZONE, 2, cv2.LINE_AA)

        for ln in self.lines:
            p1 = (int(ln["x1"]), int(ln["y1"]))
            p2 = (int(ln["x2"]), int(ln["y2"]))
            color = COL_FLOW if ln.get("line_type") == "flow" else COL_LINE
            cv2.line(self.canvas, p1, p2, color, 2)
            cv2.circle(self.canvas, p1, 5, color, -1)
            cv2.circle(self.canvas, p2, 5, color, -1)
            cv2.putText(self.canvas, ln["line_id"], (p1[0] + 6, p1[1] - 8),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2, cv2.LINE_AA)
            # mũi tên inside cho line đã chốt
            mx = (p1[0] + p2[0]) // 2
            my = (p1[1] + p2[1]) // 2
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            nrm = max(1.0, (dx * dx + dy * dy) ** 0.5)
            nx, ny = -dy / nrm, dx / nrm
            if ln.get("inside_side", "positive") == "negative":
                nx, ny = -nx, -ny
            tip = (int(mx + nx * 50), int(my + ny * 50))
            cv2.arrowedLine(self.canvas, (mx, my), tip, color, 2, tipLength=0.25)

        if self.points:
            for i, p in enumerate(self.points):
                cv2.circle(self.canvas, p, 5, COL_POINT, -1)
                cv2.putText(self.canvas, str(i + 1), (p[0] + 7, p[1] - 6),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, COL_POINT, 1, cv2.LINE_AA)
            if len(self.points) >= 2:
                color = COL_ZONE if self.mode == "ZONE" else (COL_FLOW if self.line_type == "flow" else COL_LINE)
                for i in range(1, len(self.points)):
                    cv2.line(self.canvas, self.points[i - 1], self.points[i], color, 2)
                if self.mode == "ZONE" and len(self.points) >= 3:
                    cv2.line(self.canvas, self.points[-1], self.points[0], color, 1)
                if self.mode == "LINE" and len(self.points) == 2:
                    self._arrow_normal(self.points[0], self.points[1])

        # Đặt thanh công cụ ngoài ảnh để vẽ được cả phần sát mép trên.
        self.canvas = cv2.copyMakeBorder(self.canvas, HUD_HEIGHT, 0, 0, 0, cv2.BORDER_CONSTANT, value=COL_HUD)
        l1 = (f"{self.camera_id}  frame={self.frame_w}x{self.frame_h}  |  mode={self.mode}  "
              f"|  pts={len(self.points)}  zones={len(self.zones)}  lines={len(self.lines)}"
              f"{'  *UNSAVED*' if self.dirty else ''}")
        l2 = ("L-click add | R-click undo pt | z=mode | c=commit | x=undo commit | r=reset | "
              "i=flip | s=save | q=save&quit")
        l3 = f"f=type: {self.line_type} | arrow: IN (red), FORWARD (yellow) | side={self.inside_side}"
        cv2.putText(self.canvas, l1, (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5, COL_TEXT, 1, cv2.LINE_AA)
        cv2.putText(self.canvas, l2, (10, 44), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (180, 255, 180), 1, cv2.LINE_AA)
        cv2.putText(self.canvas, l3, (10, 64), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 220, 140), 1, cv2.LINE_AA)
        if self.warnings:
            cv2.putText(self.canvas, "! " + self.warnings[0][:90], (10, 84),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, COL_WARN, 1, cv2.LINE_AA)
        if self.display_scale != 1.0:
            return cv2.resize(self.canvas, None, fx=self.display_scale, fy=self.display_scale)
        return self.canvas

    # ------------------------------------------------------------------ mouse
    def on_mouse(self, event: int, x: int, y: int, flags: int, param) -> None:  # noqa: ARG002
        if event == cv2.EVENT_LBUTTONDOWN:
            fx = int(round(x / self.display_scale))
            fy = int(round(y / self.display_scale)) - HUD_HEIGHT
            if fy < 0:
                return
            fx = max(0, min(self.frame_w - 1, fx))
            fy = max(0, min(self.frame_h - 1, fy))
            if self.mode == "LINE" and len(self.points) >= 2:
                print("Line chỉ có 2 điểm. Bấm 'c' để chốt, 'r' để vẽ lại.")
                return
            self.points.append((fx, fy))
            print(f"  point {len(self.points)}: ({fx}, {fy})")
        elif event == cv2.EVENT_RBUTTONDOWN:
            if self.points:
                print(f"  undo point {self.points.pop()}")

    # ------------------------------------------------------------------ commit
    def commit_shape(self) -> bool:
        if self.mode == "ZONE":
            if len(self.points) < 3:
                print(f"ZONE cần >= 3 điểm (đang có {len(self.points)}).")
                return False
            # Tên zone theo topology (Z_NW/Z_S/Z_SW); nếu đã có thì thêm hậu tố
            base = CAMERA_ZONE.get(self.camera_id, f"Z_{self.camera_id}")
            existing_ids = {z["zone_id"] for z in self.zones}
            zid = base if base not in existing_ids else f"{base}_{self.zone_seq:02d}"
            self.zone_seq += 1
            self.zones.append({
                "zone_id": zid,
                "camera_id": self.camera_id,
                "polygon": [[int(x), int(y)] for x, y in self.points],
                "area_m2": None,
            })
            self.points = []
            self.dirty = True
            print(f"[commit] zone {zid} ({len(self.zones[-1]['polygon'])} đỉnh)")
            return True

        if len(self.points) != 2:
            print(f"LINE cần đúng 2 điểm (đang có {len(self.points)}).")
            return False
        # Line ID: L_<hậu tố zone>_<số>
        zname = CAMERA_ZONE.get(self.camera_id, self.camera_id)
        suffix = zname.removeprefix("Z_")
        prefix = f"F_{self.camera_id}" if self.line_type == "flow" else f"L_{suffix}"
        lid = f"{prefix}_{self.line_seq:02d}"
        self.line_seq += 1
        (x1, y1), (x2, y2) = self.points
        self.lines.append({
            "line_id": lid,
            "line_type": self.line_type,
            "zone_id": zname if self.line_type == "boundary" else None,
            "camera_id": self.camera_id,
            "edge_id": None,
            "x1": int(x1), "y1": int(y1),
            "x2": int(x2), "y2": int(y2),
            "inside_side": self.inside_side,
        })
        self.points = []
        self.dirty = True
        print(f"[commit] line {lid} ({x1},{y1})->({x2},{y2}) inside={self.inside_side}")
        self.warnings = self._check_duplicate_lines()
        for w in self.warnings:
            print(f"  [WARN] {w}")
        return True

    def undo_commit(self) -> None:
        """Xoá shape cuối vừa chốt (zone hoặc line) theo thứ tự ưu tiên line."""
        if self.lines:
            removed = self.lines.pop()
            print(f"[undo] xoá line {removed['line_id']}")
        elif self.zones:
            removed = self.zones.pop()
            print(f"[undo] xoá zone {removed['zone_id']}")
        else:
            print("[undo] không có shape nào để xoá.")
            return
        self._next_ids()
        self.dirty = True
        self.warnings = self._check_duplicate_lines()

    # ------------------------------------------------------------------ save
    def save(self) -> None:
        existing: dict = {}
        if GEOMETRY_PATH.exists():
            existing = yaml.safe_load(GEOMETRY_PATH.read_text(encoding="utf-8")) or {}

        keep_lines = [ln for ln in (existing.get("lines") or []) if ln.get("camera_id") != self.camera_id]
        keep_zones = [z for z in (existing.get("zones") or []) if z.get("camera_id") != self.camera_id]

        existing["site_id"] = existing.get("site_id", "PLAZA_01")
        existing["session_id"] = existing.get("session_id", "session_001")
        existing["lines"] = keep_lines + self.lines
        existing["zones"] = keep_zones + self.zones
        existing.setdefault("line_counting", {"margin_ratio": 0.05, "min_consecutive": 2, "hysteresis_px": 4.0, "min_dwell_seconds": 0.5})
        existing.setdefault("zone_occupancy", {"window_seconds": 60.0})
        existing.setdefault("tracking_motion", {
            "min_track_frames": 10, "smoothing_window": 5,
            "stationary_speed_px": 5.0, "meters_per_pixel": 0.0,
        })

        GEOMETRY_PATH.write_text(
            yaml.safe_dump(existing, sort_keys=False, allow_unicode=True,
                           default_flow_style=None, width=1000),
            encoding="utf-8",
        )
        self.dirty = False
        print(f"[save] {GEOMETRY_PATH.name}: camera={self.camera_id} "
              f"zones={len(self.zones)} lines={len(self.lines)} "
              f"(tổng file: {len(existing['zones'])} zone, {len(existing['lines'])} line)")


def load_frame_any_size(camera_id: str) -> np.ndarray | None:
    p = REPO_ROOT / "artifacts" / "frames" / f"{camera_id}_clean.jpg"
    if p.is_file():
        img = cv2.imread(str(p))
        if img is not None:
            return img
    print(f"Không có {p.name}. Chạy: python scripts\\extract_frames.py")
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Vẽ zone/line bằng chuột")
    ap.add_argument("--camera", required=True, help="CAM01 ... CAM07")
    ap.add_argument("--window-width", type=int, default=0,
                    help="0 hoặc >= frame width: hiển thị 1:1 (khuyến nghị)")
    args = ap.parse_args(argv)

    frame = load_frame_any_size(args.camera)
    if frame is None:
        return 1

    h, w = frame.shape[:2]
    scale = 1.0
    if args.window_width and 0 < args.window_width < w:
        scale = args.window_width / w
        print(f"Cửa sổ nhỏ hơn frame -> scale={scale:.3f}. Khuyến nghị --window-width 0.")

    drawer = Drawer(frame, args.camera, display_scale=scale)
    n_existing = drawer.load_existing()

    win = f"draw_geometry {args.camera} {w}x{h}"
    cv2.namedWindow(win, cv2.WINDOW_AUTOSIZE)
    cv2.imshow(win, drawer.render())
    cv2.setMouseCallback(win, drawer.on_mouse)

    print(f"\nFrame {w}x{h} | đã có {n_existing} shape sẵn có (vẽ trên màn hình).")
    print("Phím: L-click add | R-click undo point | c=commit | x=undo commit | z=mode | "
          "r=reset | i=flip IN | s=save | q=save&quit")

    while True:
        cv2.imshow(win, drawer.render())
        key = cv2.waitKey(20) & 0xFF

        if key == ord("q") or key == 27:
            if drawer.points:
                drawer.commit_shape()
            if drawer.dirty or drawer.zones or drawer.lines:
                drawer.save()
            print("Thoát.")
            break
        if key == ord("c"):
            drawer.commit_shape()
        if key == ord("f"):
            drawer.line_type = "flow" if drawer.line_type == "boundary" else "boundary"
            if not drawer.points:
                drawer.mode = "LINE"
        if key == ord("s"):
            drawer.save()
            print("Đã lưu. Cửa sổ vẫn mở.")
        if key == ord("x"):
            drawer.undo_commit()
        if key == ord("z"):
            if drawer.points:
                print("Còn điểm chưa chốt; bấm 'c' hoặc 'r' trước.")
                continue
            drawer.mode = "LINE" if drawer.mode == "ZONE" else "ZONE"
            print(f"[mode] {drawer.mode}")
        if key == ord("r"):
            drawer.points = []
            print("Reset điểm.")
        if key == ord("i"):
            drawer.inside_side = "negative" if drawer.inside_side == "positive" else "positive"
            print(f"inside_side -> {drawer.inside_side}")

    cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
