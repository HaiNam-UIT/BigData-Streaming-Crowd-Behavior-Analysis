"""Rebuild the GD4.1 homographies and check the same pavement features across views."""

import argparse
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

import cv2
import numpy as np
import yaml

from spatial.plaza import CAMERAS, ROOT, Camera, load_config, on_grid


def check_landmarks(cfg):
    cams = {name: Camera(cfg["cameras"][name]) for name in CAMERAS}
    errors = {name: [] for name in cams}
    marks, distances = {}, []
    for label, views in cfg["landmarks"].items():
        if len(views) < 2 or not views.keys() <= cams.keys():
            raise ValueError(f"{label} requires at least two known views")
        xy = np.array([cams[name].to_ground([uv])[0] for name, uv in views.items()])
        if not on_grid(xy).all():
            raise ValueError(f"Invalid projection at {label}")
        # No survey truth is available. Compare each view only against the other views.
        for i, name in enumerate(views):
            other = np.median(np.delete(xy, i, axis=0), axis=0)
            errors[name].append(float(np.linalg.norm(xy[i] - other)))
        gaps = [float(np.linalg.norm(a-b)) for a, b in combinations(xy, 2)]
        distances.extend(gaps)
        marks[label] = dict(center_m=np.median(xy, axis=0).round(4).tolist(),
                            views_m=dict(zip(views, xy.round(4).tolist())), max_gap_m=round(max(gaps), 4))
    results = {}
    for name, cam in cams.items():
        pts = np.array([v[name] for v in cfg["landmarks"].values() if name in v])
        if len(pts) < 4 or np.linalg.matrix_rank(pts - pts.mean(axis=0)) < 2:
            raise ValueError(f"Insufficient landmark spread for {name}")
        err = errors[name]
        results[name] = dict(center_m=cam.center.round(4).tolist(), landmarks=len(err),
                             median_m=round(float(np.median(err)), 4), max_m=round(max(err), 4),
                             ground_to_ideal_px=cam.H.tolist(), ideal_px_to_ground=cam.inverse.tolist())
    return dict(site_id=cfg["site_id"], session_id=cfg["session_id"], size=cfg["landmark_size"],
                cameras=results, landmarks=marks, pairs=len(distances),
                gap_m=dict(zip(("p50", "p95", "max"), np.percentile(distances, [50, 95, 100]).round(4).tolist())))


def features(image):
    return cv2.SIFT_create(nfeatures=5500).detectAndCompute(image, None)


def video_paths(cfg):
    sources = yaml.safe_load((ROOT / "producer/video_sources.yaml").read_text(encoding="utf8"))
    if any(sources[k] != cfg[k] for k in ("site_id", "session_id")):
        raise ValueError("Unexpected source session")
    return {row["camera_id"]: ROOT / row["file"] for row in sources["cameras"]}


def render_marks(cfg, directory, source_frames=range(1300, 20300, 1100)):
    """Temporal medians reveal static pavement even when a group walks past."""
    directory.mkdir(parents=True, exist_ok=True)
    for name, path in video_paths(cfg).items():
        cap = cv2.VideoCapture(str(path))
        frames = []
        try:
            for frame in source_frames:
                if not cap.set(cv2.CAP_PROP_POS_FRAMES, frame):
                    raise ValueError(f"Cannot seek {name} frame {frame}")
                ok, image = cap.read()
                if not ok or image.shape[:2][::-1] != tuple(cfg["source_size"]):
                    raise ValueError(f"Cannot read {name} frame {frame}")
                frames.append(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
        finally:
            cap.release()
        bg = cv2.resize(np.median(frames, axis=0).astype("uint8"), tuple(cfg["landmark_size"]))
        bg = cv2.createCLAHE(clipLimit=3, tileGridSize=(8, 4)).apply(bg)
        canvas = cv2.cvtColor(bg, cv2.COLOR_GRAY2BGR)
        for key, views in cfg["landmarks"].items():
            if name in views:
                x, y = map(round, views[name])
                cv2.circle(canvas, (x, y), 6, (0, 20, 255), 1, cv2.LINE_AA)
                cv2.putText(canvas, key[-2:], (x-8, y-8), cv2.FONT_HERSHEY_SIMPLEX,
                            .42, (0, 30, 210), 1, cv2.LINE_AA)
        if not cv2.imwrite(str(directory / f"{name}.png"), canvas):
            raise OSError(f"Could not save preview for {name}")


def check_videos(cfg, references):
    """Validate camera assignment and distortion against EPFL's undistorted sample."""
    videos = video_paths(cfg)
    results = {}
    for index, name in enumerate(CAMERAS, 1):
        cam = Camera(cfg["cameras"][name], cfg["source_size"])
        ref = references / f"C{index}/00000000.png"
        if sha256(ref.read_bytes()).hexdigest() != cfg["cameras"][name]["reference_sha256"]:
            raise ValueError(f"Wrong WILDTRACK reference for {name}")
        key, desc = features(cv2.imread(str(ref), cv2.IMREAD_GRAYSCALE))
        cap = cv2.VideoCapture(str(videos[name]))
        checks = []
        try:
            for frame in (0, 4670, 19000):
                if frame and not cap.set(cv2.CAP_PROP_POS_FRAMES, frame):
                    raise ValueError(f"Cannot seek {name} frame {frame}")
                ok, image = cap.read()
                if (not ok or image.shape[:2][::-1] != cam.size
                        or round(cap.get(cv2.CAP_PROP_POS_FRAMES)) != frame + 1):
                    raise ValueError(f"Cannot read {name} frame {frame}")
                pts, local = features(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
                cv2.setRNGSeed(41)
                matcher = cv2.FlannBasedMatcher(dict(algorithm=1, trees=5), dict(checks=80))
                # Repeated patterns on the steps can match many points to one feature.
                forward = matcher.knnMatch(local, desc, k=2)
                reverse = {a.queryIdx: a.trainIdx for a, b in matcher.knnMatch(desc, local, k=2)
                           if a.distance < .73*b.distance}
                matches = [a for a, b in forward if a.distance < .73*b.distance
                           and reverse.get(a.trainIdx) == a.queryIdx]
                if len(matches) < 30:
                    raise ValueError(f"Too few feature matches on {name} frame {frame}")
                uv = np.array([pts[m.queryIdx].pt for m in matches])
                target = np.array([key[m.trainIdx].pt for m in matches])
                raw = np.linalg.norm(uv - target, axis=1)
                corrected = np.linalg.norm(cam.undistort(uv) - target, axis=1)
                hits = int(np.sum(corrected < 3))
                checks.append(dict(frame=frame, matches=len(matches), within_3px=hits,
                                   median_raw_px=round(float(np.median(raw)), 3),
                                   median_corrected_px=round(float(np.median(corrected)), 3)))
                print(name, checks[-1], flush=True)
                if hits < 30 or hits <= len(matches)/2 or hits <= int(np.sum(raw < 3)):
                    raise ValueError(f"Check camera assignment and lens on {name} frame {frame}")
        finally:
            cap.release()
        results[name] = checks
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--references", type=Path, help="WILDTRACK Image_subsets folder to check against local videos")
    parser.add_argument("--previews", type=Path, help="Render marked backgrounds from the local videos")
    parser.add_argument("--out", type=Path, default=ROOT / "artifacts/runs/gd41/report.json")
    args = parser.parse_args()
    cfg = load_config()
    result = check_landmarks(cfg)
    print(result["pairs"], result["gap_m"])
    if args.references:
        result["video_checks"] = check_videos(cfg, args.references)
    if args.previews:
        render_marks(cfg, args.previews)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
