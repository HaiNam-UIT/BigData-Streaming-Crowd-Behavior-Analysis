"""Tự động đề xuất virtual line từ dữ liệu tracking thực tế.

Thay vì đoán toạ độ từ ảnh, script dùng vị trí + hướng di chuyển của người
mà YOLO+ByteTrack đã detect, để đặt line đúng chỗ:

1. Đọc tracking_results.csv của một camera (từ một run có sẵn).
2. Tính vector di chuyển chủ đạo của dòng người (PCA trên quỹ đạo track).
3. Đặt line VUÔNG GÓC hướng di chuyển, tại vị trí trung tâm vùng người tập trung.
4. Kéo dài line đủ dài để bao phủ phân bố người hiện tại (percentile 5..95).
5. Chọn phía FORWARD theo phân bố điểm. Kiểm tra lại mũi tên sau khi áp dụng.

Chạy:
  .\\.venv\\Scripts\\python.exe scripts\\auto_geometry.py --run check_final
  .\\.venv\\Scripts\\python.exe scripts\\auto_geometry.py --run check_final --cameras CAM01 CAM03 --apply
  .\\.venv\\Scripts\\python.exe scripts\\auto_geometry.py --run check_final --report

--apply : cập nhật flow chính F_<camera>_01, giữ nguyên các line khác và polygon
--report: chỉ in toạ độ, không ghi
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        pass

REPO_ROOT = Path(__file__).resolve().parent.parent
GEOMETRY_PATH = REPO_ROOT / "configs" / "geometry.yaml"


def load_tracking(run_dir: Path, camera_id: str) -> pd.DataFrame | None:
    p = run_dir / camera_id / "tracking_results.csv"
    if not p.is_file():
        print(f"  [SKIP] không thấy {p}")
        return None
    df = pd.read_csv(p)
    if df.empty or "track_id" not in df.columns:
        print(f"  [SKIP] {p.name} rỗng hoặc thiếu track_id")
        return None
    return df[df["track_id"].notna()].copy()


def analyze(df: pd.DataFrame) -> dict:
    """Tính hướng di chuyển chủ đạo + vị trí trung tâm + độ rộng phân bố.

    Phương án quan trọng: người đi qua một lối thường đi CẢ HAI chiều
    (vào và ra), nên vector trung bình triệt tiêu. Thay vì gộp, ta giữ
    từng vector — vì IN và OUT cùng nằm dọc MỘT trục, nên dùng PCA
    trên TOÀN BỘ vector đã triệt tiêu dấu (làm tròn về nửa vòng tròn).
    """
    df = df.copy()
    df["track_id"] = df["track_id"].astype(int)
    df = df.sort_values(["track_id", "frame_id"])

    xs = df["bottom_center_x"].to_numpy(dtype=float)
    ys = df["bottom_center_y"].to_numpy(dtype=float)

    raw = []
    for _, g in df.groupby("track_id"):
        if len(g) < 12:
            continue
        x0, y0 = float(g.iloc[0]["bottom_center_x"]), float(g.iloc[0]["bottom_center_y"])
        x1, y1 = float(g.iloc[-1]["bottom_center_x"]), float(g.iloc[-1]["bottom_center_y"])
        dx, dy = x1 - x0, y1 - y0
        dist = math.hypot(dx, dy)
        if dist < 40 or dist > 900:   # quá ngắn (jitter) hoặc quá dài (ID switch)
            continue
        raw.append((dx, dy, dist))

    if len(raw) < 10:
        return {"error": f"chỉ có {len(raw)} track di chuyển đủ tin (cần >=10)"}

    arr = np.array(raw)
    vecs = arr[:, :2]
    lens = arr[:, 2][:, None]
    unit = vecs / lens                     # vector đơn vị
    # Dùng toạ độ THỰC (không chỉ hướng) để weighted PCA theo độ dài di chuyển
    w = np.clip(lens, 1, 400) / 400.0
    weighted = vecs * w

    # Trục chính = eigenvector của ma trận hiệp phương sai
    cov = np.cov(weighted.T)
    eigvals, eigvecs = np.linalg.eigh(cov)
    direction = eigvecs[:, np.argmax(eigvals)]
    dir_x, dir_y = float(direction[0]), float(direction[1])
    n = math.hypot(dir_x, dir_y) or 1.0
    dir_x, dir_y = dir_x / n, dir_y / n
    # ổn định dấu: dir_y <= 0
    if dir_y > 0:
        dir_x, dir_y = -dir_x, -dir_y

    # Vector vuông góc = hướng của line
    perp_x, perp_y = -dir_y, dir_x

    cx, cy = float(np.median(xs)), float(np.median(ys))
    t = (xs - cx) * perp_x + (ys - cy) * perp_y
    s = (xs - cx) * dir_x + (ys - cy) * dir_y

    t_lo, t_hi = (float(v) for v in np.percentile(t, [2, 98]))
    s_mid = float(np.median(s))

    p1 = (cx + t_lo * perp_x + s_mid * dir_x, cy + t_lo * perp_y + s_mid * dir_y)
    p2 = (cx + t_hi * perp_x + s_mid * dir_x, cy + t_hi * perp_y + s_mid * dir_y)

    # Ước lượng chất lượng: hướng có "rõ" không?
    # eigenvalue lớn nhất so với nhỏ nhất -> càng cao càng rõ trục
    order = np.sort(eigvals)[::-1]
    axis_ratio = float(order[0] / order[1]) if order[1] > 1e-9 else 999.0

    # inside_side: chọn phía có NHIỀU người thường trú hơn = phía zone
    ldx, ldy = p2[0] - p1[0], p2[1] - p1[1]
    L = math.hypot(ldx, ldy) or 1.0
    nx, ny = -ldy / L, ldx / L
    d = (xs - p1[0]) * nx + (ys - p1[1]) * ny
    pos = int((d > 0).sum())
    neg = int((d < 0).sum())
    inside = "positive" if pos >= neg else "negative"

    return {
        "x1": round(p1[0], 1), "y1": round(p1[1], 1),
        "x2": round(p2[0], 1), "y2": round(p2[1], 1),
        "length_px": round(L, 1),
        "direction_deg": round(math.degrees(math.atan2(-dir_y, dir_x)) % 360, 1),
        "inside_side": inside,
        "people_pos_side": pos, "people_neg_side": neg,
        "tracks_used": len(raw),
        "axis_ratio": round(axis_ratio, 2),
    }


def clamp_to_frame(rec: dict, w: int = 960, h: int = 540) -> dict:
    """Ép 2 đầu line nằm trong khung (vì app.py sẽ cảnh báo nếu vượt)."""
    for k, limit, axis in (("x1", w, "x"), ("x2", w, "x"), ("y1", h, "y"), ("y2", h, "y")):
        v = rec[k]
        if v < 0:
            rec[k] = 0.0
        elif v > limit - 1:
            rec[k] = float(limit - 1)
    return rec


def apply_to_yaml(camera_id: str, rec: dict) -> None:
    data = yaml.safe_load(GEOMETRY_PATH.read_text(encoding="utf-8")) or {}
    lines = data.get("lines") or []
    # Chỉ cập nhật mặt cắt flow chính. Không suy ra biên polygon từ quỹ đạo.
    flow_id = f"F_{camera_id}_01"
    old = next((ln for ln in lines if ln.get("camera_id") == camera_id
                and ln.get("line_type") == "flow" and ln.get("line_id") == flow_id), {})
    kept = [ln for ln in lines if ln is not old]
    new_line = {
        "line_id": flow_id,
        "line_type": "flow",
        "camera_id": camera_id,
        "edge_id": old.get("edge_id"),
        "x1": rec["x1"], "y1": rec["y1"],
        "x2": rec["x2"], "y2": rec["y2"],
        "inside_side": rec["inside_side"],
    }
    kept.append(new_line)
    data["lines"] = kept
    GEOMETRY_PATH.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=None, width=1000),
        encoding="utf-8",
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Tự đề xuất virtual line từ tracking thật")
    ap.add_argument("--run", required=True, help="tên run trong artifacts/runs/ (vd check_final)")
    ap.add_argument("--cameras", nargs="*", default=None)
    ap.add_argument("--apply", action="store_true", help="chỉ cập nhật flow F_<camera>_01")
    ap.add_argument("--report", action="store_true", help="chỉ in")
    ap.add_argument("--frame-width", type=int, default=960)
    ap.add_argument("--frame-height", type=int, default=540)
    args = ap.parse_args(argv)

    run_dir = REPO_ROOT / "artifacts" / "runs" / args.run
    if not run_dir.is_dir():
        print(f"Không thấy run: {run_dir}")
        return 1

    cams = args.cameras or [d.name for d in run_dir.iterdir() if d.is_dir()]
    cams = sorted(cams)

    print(f"=== Tự đề xuất line từ run {args.run} ===")
    print(f"{'CAM':<7}{'len':>6}{'dir°':>6}{'axis':>6}  {'inside':<9}{'pos/neg':>12}  p1 -> p2")
    results = {}
    for cam in cams:
        df = load_tracking(run_dir, cam)
        if df is None:
            continue
        rec = analyze(df)
        if "error" in rec:
            print(f"{cam:<7} SKIP: {rec['error']}")
            continue
        rec = clamp_to_frame(rec, args.frame_width, args.frame_height)
        results[cam] = rec
        print(
            f"{cam:<7}{rec['length_px']:>6.0f}{rec['direction_deg']:>6.0f}"
            f"{rec['axis_ratio']:>6.1f}  "
            f"{rec['inside_side']:<9}{rec['people_pos_side']:>6}/{rec['people_neg_side']:<6}  "
            f"({rec['x1']:.0f},{rec['y1']:.0f}) -> ({rec['x2']:.0f},{rec['y2']:.0f})"
        )

    if args.apply and results:
        for cam, rec in results.items():
            apply_to_yaml(cam, rec)
        print(f"\nĐã ghi {len(results)} line vào {GEOMETRY_PATH.name} (giữ nguyên zone).")
    elif args.report or not args.apply:
        print("\nChạy lại với --apply để ghi vào configs/geometry.yaml")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
