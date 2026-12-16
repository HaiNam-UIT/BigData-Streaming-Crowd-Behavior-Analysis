"""Compare the two live detection endpoints with synchronized Plaza CLI runs."""

import argparse
import csv
import json
from collections import defaultdict
from contextlib import ExitStack, closing
from pathlib import Path

import cv2
import httpx

from ai_service.config import DEFAULT_CONFIG_PATH, REPO_ROOT, load_yaml
from ai_service.preprocessing import ReplayTimeline, iter_frames


def compare(expected, actual):
    """Match boxes by their nearest coordinates, independent of YOLO output order."""
    if len(actual) != len(expected):
        return None, None
    remaining = list(actual)
    max_px = max_conf = 0.0
    for box, score in expected:
        def distance(item):
            return max(abs(a - b) for a, b in zip(box, item["xyxy"], strict=True))

        match = min(remaining, key=distance)
        max_px = max(max_px, distance(match))
        max_conf = max(max_conf, abs(score - match["confidence"]))
        remaining.remove(match)
    return max_px, max_conf


def reference(directory, camera, timeline, start, duration, width, stack, health):
    path = directory / camera
    meta = json.loads((path / "run_metadata.json").read_text(encoding="utf8"))
    cfg = meta["config"]
    if (cfg["tracking"] or cfg["sample_fps"] != timeline.fps or cfg["skip_seconds"] != start
            or cfg["limit_seconds"] != duration or cfg["model"] != health["model"]
            or cfg["imgsz"] != health["imgsz"] or meta["camera_id"] != camera):
        raise ValueError(f"Kiểm tra lại cấu hình CLI tại {path}")
    frames = iter_frames(REPO_ROOT / meta["source"], sample_fps=timeline.fps,
                         resize_width=width, skip_seconds=start, timeline=timeline)
    boxes = defaultdict(list)
    with (path / "tracking_results.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            coords = [float(row["bbox_" + key]) for key in ("x1", "y1", "x2", "y2")]
            key = (row["camera_id"], int(row["frame_id"]), row["timestamp"])
            boxes[key].append((coords, float(row["confidence"])))
    return stack.enter_context(closing(frames)), boxes, meta["stats"]["frames_read"]


def post(client, items, batch):
    files = [("images" if batch else "image", ("frame.png", image, "image/png"))
             for _, image, _, _ in items]
    metadata = [meta for meta, *_ in items]
    response = client.post("/detect/batch" if batch else "/detect", files=files,
                           data={"metadata": json.dumps(metadata if batch else metadata[0])})
    response.raise_for_status()
    return response.json() if batch else [response.json()]


def check_window(client, args, start, health):
    config = load_yaml(REPO_ROOT / "producer/video_sources.yaml")
    width = load_yaml(DEFAULT_CONFIG_PATH)["video"]["resize_width"]
    timelines = {cam["camera_id"]: ReplayTimeline.from_config(config["timeline"], cam["camera_id"])
                 for cam in config["cameras"]}
    fps = config["timeline"]["fps"]
    directory = args.root / f"cli-{start}"
    with ExitStack() as stack:
        sources = {cam: reference(directory, cam, tl, start, args.duration, width, stack, health)
                   for cam, tl in timelines.items()}
        seen = defaultdict(int)
        for tick in range(start * fps, (start + args.duration) * fps):
            items = []
            for cam, timeline in timelines.items():
                frame_id = timeline.source_frame(tick)
                if frame_id is None:
                    continue
                frames, boxes, _ = sources[cam]
                packet = next(frames)
                if packet.frame_id != frame_id:
                    raise ValueError(f"Sai frame nguồn {cam} tại tick {tick}")
                timestamp = packet.timestamp.isoformat()
                meta = dict(camera_id=cam, frame_id=frame_id, timestamp=timestamp)
                expected = boxes.pop((cam, frame_id, timestamp), [])
                ok, png = cv2.imencode(".png", packet.frame, [cv2.IMWRITE_PNG_COMPRESSION, 1])
                if not ok:
                    raise ValueError("Không mã hóa được PNG")
                items.append((meta, png.tobytes(), expected, packet.frame.shape[:2]))
                seen[cam] += 1
            if not items:
                continue
            if tick % 2:
                items.reverse()
            single = [post(client, [item], False)[0] for item in items]
            batch = post(client, items, True)
            for (meta, _, expected, shape), one, many in zip(items, single, batch, strict=True):
                row = dict(tick=tick, **meta, cli=len(expected))
                for name, result in [("single", one), ("batch", many)]:
                    if (any(result[k] != v for k, v in meta.items())
                            or (result["height"], result["width"]) != shape):
                        raise ValueError(f"Sai metadata {name} {meta}")
                    actual = result["detections"]
                    px, conf = compare(expected, actual)
                    row[name] = len(actual)
                    row[name + "_px"] = px
                    row[name + "_conf"] = conf
                    row[name + "_ok"] = px is not None and px <= 0.1 and conf <= 0.001
                yield row
        for cam, (_, boxes, total) in sources.items():
            if seen[cam] != total or boxes:
                raise ValueError(f"Thiếu dữ liệu đối chiếu {directory / cam}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--root", type=Path, default=REPO_ROOT / "artifacts/runs/gd2_3/fp32")
    parser.add_argument("--starts", nargs="+", type=int, default=[158, 836, 2050])
    parser.add_argument("--duration", type=int, default=3)
    args = parser.parse_args()
    rows = []
    with httpx.Client(base_url=args.url, timeout=60, trust_env=False) as client:
        health = client.get("/health").raise_for_status().json()
        print(health, flush=True)
        for start in args.starts:
            rows.extend(check_window(client, args, start, health))
            print(f"{start}s: {len(rows)} frames cumulative", flush=True)
    if not rows:
        raise RuntimeError("Không có frame để kiểm tra")
    with (args.root / "comparison.csv").open("w", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for cam in sorted({r["camera_id"] for r in rows}):
        subset = [r for r in rows if r["camera_id"] == cam]
        print(cam, len(subset), {k: sum(r[k] for r in subset)
                                for k in ["cli", "single", "batch", "single_ok", "batch_ok"]})
    if not all(r["single_ok"] and r["batch_ok"] for r in rows):
        raise SystemExit("Có sai khác, kiểm tra comparison.csv")


if __name__ == "__main__":
    main()
