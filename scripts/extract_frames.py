"""Trích frame đại diện từ mỗi camera để vẽ zone/line (F04/F05 annotation).

Mục đích:
- Lấy 1 frame sạch (không logo, không black) từ mỗi camera.
- Resize về đúng kích thước mà AI sẽ xử lý (resize_width trong configs/app.yaml).
- Vẽ lưới toạ độ để đọc pixel dễ hơn khi vẽ zone bằng tay.

Output: artifacts/frames/<camera_id>_grid.jpg  (có lưới)
        artifacts/frames/<camera_id>_clean.jpg (không lưới, nền tảng để vẽ)

Chạy:
  .\\.venv\\Scripts\\python.exe scripts\\extract_frames.py
  .\\.venv\\Scripts\\python.exe scripts\\extract_frames.py --at-seconds 120 --cameras CAM01
"""

from __future__ import annotations

import argparse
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


def load_yaml(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def draw_grid(img: np.ndarray, step: int = 100) -> np.ndarray:
    """Vẽ lưới với nhãn toạ độ pixel (đen trên nền vàng mờ để dễ đọc)."""
    out = img.copy()
    h, w = out.shape[:2]
    overlay = out.copy()
    for x in range(0, w, step):
        cv2.line(overlay, (x, 0), (x, h), (0, 255, 255), 1)
        cv2.putText(out, str(x), (x + 3, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 255), 1, cv2.LINE_AA)
    for y in range(0, h, step):
        cv2.line(overlay, (0, y), (w, y), (0, 255, 255), 1)
        cv2.putText(out, str(y), (3, y + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 255), 1, cv2.LINE_AA)
    cv2.addWeighted(overlay, 0.55, out, 0.45, 0, out)
    cv2.putText(
        out, f"{w}x{h}", (w - 140, h - 12),
        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA,
    )
    return out


def grab_frame(video: Path, at_seconds: float, resize_width: int) -> np.ndarray | None:
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        return None
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        # Seek theo vị trí frame
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(at_seconds * fps)))
        ok, frame = cap.read()
        if not ok:
            # fallback: đọc từ đầu rồi tua
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            for _ in range(int(at_seconds * fps)):
                if not cap.grab():
                    break
            ok, frame = cap.retrieve()
        if not ok:
            return None
        if resize_width and resize_width > 0 and frame.shape[1] != resize_width:
            scale = resize_width / float(frame.shape[1])
            nh = max(1, int(round(frame.shape[0] * scale)))
            frame = cv2.resize(frame, (resize_width, nh), interpolation=cv2.INTER_AREA)
        return frame
    finally:
        cap.release()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Trích frame + lưới toạ độ để vẽ geometry")
    ap.add_argument("--at-seconds", type=float, default=60.0, help="Vị trí lấy frame (mặc định 60s)")
    ap.add_argument("--cameras", nargs="*", default=None, help="Chỉ lấy các camera này")
    ap.add_argument("--resize-width", type=int, default=None, help="Mặc định lấy từ configs/app.yaml")
    ap.add_argument("--grid-step", type=int, default=100, help="Bước lưới pixel")
    ap.add_argument("--out", default=None, help="Thư mục output; mặc định artifacts/frames")
    args = ap.parse_args(argv)

    app_cfg = load_yaml(REPO_ROOT / "configs" / "app.yaml")
    resize_width = (
        args.resize_width
        if args.resize_width is not None
        else int(app_cfg.get("video", {}).get("resize_width", 0) or 0)
    )
    sources = load_yaml(REPO_ROOT / "producer" / "video_sources.yaml")
    cameras = sources.get("cameras") or []
    if args.cameras:
        wanted = set(args.cameras)
        cameras = [c for c in cameras if c.get("camera_id") in wanted]

    out_dir = Path(args.out) if args.out else REPO_ROOT / "artifacts" / "frames"
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"resize_width = {resize_width} (lưới vẽ trên frame đã resize)")
    print(f"Frame lấy tại {args.at_seconds:.0f}s")
    print("-" * 70)

    ok_count = 0
    for cam in cameras:
        cam_id = cam.get("camera_id")
        rel = cam.get("file")
        if not cam_id or not rel:
            print(f"[SKIP] {cam_id}: thiếu camera_id hoặc file")
            continue
        video = Path(rel)
        if not video.is_absolute():
            video = REPO_ROOT / video
        if not video.is_file():
            print(f"[SKIP] {cam_id}: không thấy file {video}")
            continue

        frame = grab_frame(video, args.at_seconds, resize_width)
        if frame is None:
            print(f"[FAIL] {cam_id}: không đọc được frame")
            continue

        clean_path = out_dir / f"{cam_id}_clean.jpg"
        grid_path = out_dir / f"{cam_id}_grid.jpg"
        cv2.imwrite(str(clean_path), frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
        cv2.imwrite(str(grid_path), draw_grid(frame, args.grid_step), [cv2.IMWRITE_JPEG_QUALITY, 92])
        h, w = frame.shape[:2]

        print(f"[OK]   {cam_id}: {w}x{h}")
        print(f"       clean: {clean_path}")
        print(f"       grid : {grid_path}   <- dùng file này để đọc pixel")
        ok_count += 1

    print("-" * 70)
    print(f"Xong {ok_count}/{len(cameras)} camera.")
    print("\nBước tiếp: mở file *_grid.jpg, đọc toạ độ các góc zone và 2 đầu line,")
    print("rồi điền vào configs/geometry.yaml.")
    return 0 if ok_count else 1


if __name__ == "__main__":
    raise SystemExit(main())
