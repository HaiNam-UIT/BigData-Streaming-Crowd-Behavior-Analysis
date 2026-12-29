"""Validated, offline Plaza H dashboard from the measured seven-camera session."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

import cv2
import numpy as np

from dashboard.frames import PREVIEWS
from dashboard.session import CAMERAS, ROOT, RUNS, geometry

SESSION = "plaza-H-9e32ec26433c"
H_RUN = "plaza_H_20261229_2017"
G_RUN = "plaza_G_20261229_1908"
HERE = Path(__file__).resolve().parent
PHOTO_DIR = PREVIEWS / SESSION


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def config_digest(path):
    # Git checks these two YAML files out with LF on Linux. The published H
    # protocol hashed CRLF on Windows. Evidence files still use raw bytes.
    content = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return hashlib.sha256(content).hexdigest()


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def scores(report):
    result = {}
    for row in rows(report / "results/summary.csv"):
        if row["version"] != "H":
            continue
        if row["camera"] == "all":
            key = row["split"]
        elif row["camera"] == "CAM07" and row["split"] == "test":
            key = "cam07"
        else:
            continue
        values = {k: int(row[k]) for k in ("tp", "fp", "fn", "reference", "clips")}
        tp, fp, fn = (values[k] for k in ("tp", "fp", "fn"))
        f1 = 2 * tp / (2 * tp + fp + fn)
        if tp + fn != values["reference"] or abs(f1 - float(row["f1"])) > 1e-7 or key in result:
            raise ValueError("Invalid H score")
        result[key] = dict(**values, f1=f1)
    for field in ("tp", "fp", "fn", "reference", "clips"):
        if result["test"][field] + result["calibration"][field] != result["all"][field]:
            raise ValueError("Inconsistent H splits")
    return result


def occupancy_benchmark():
    # Task 27 measures the V7 detector on still photos, independently of H's flow rule.
    sample, = [row for row in rows(ROOT / "docs/task27-benchmark.csv")
               if row["model"] == "V7" and row["experiment"] == "A" and row["camera"] == "ALL"
               and row["split"] == "test" and row["photo_reference"] == "Task1_final"]
    return dict(images=int(sample["images"]), exact=int(sample["exact"]),
                mae=float(sample["mae"]), rmse=float(sample["rmse"]))


def build(runs=RUNS):
    base = runs / H_RUN
    report = base / "report"
    manifest = json.loads((report / "manifest.json").read_bytes())
    for name in ("results/summary.csv", "results/checks.json", "run35/protocol.json",
                 "run35/events.csv", "run35/previews.json", "windows.csv"):
        if digest(report / name) != manifest[name]:
            raise ValueError(f"H evidence changed: {name}")
    checks = json.loads((report / "results/checks.json").read_bytes())
    protocol = json.loads((report / "run35/protocol.json").read_bytes())
    if (checks["session"] != SESSION or protocol["session_id"] != SESSION or protocol["counter"] != "H"
            or protocol["gpu_imgsz"] != 640 or protocol["sources"] != list(CAMERAS)
            or protocol["sha256"]["geometry.yaml"] != config_digest(ROOT / "configs/geometry.yaml")
            or protocol["sha256"]["video_sources.yaml"] != config_digest(ROOT / "producer/video_sources.yaml")):
        raise ValueError("Incompatible Plaza H profile")
    expected = defaultdict(Counter)
    for item in rows(report / "run35/events.csv"):
        tick = int(item["tick"])
        if tick < protocol["measured_ticks"]:
            expected[tick // 100 * 100][item["camera"], item["line"], int(item["track"]),
                                        int(item["source_frame"]), item["direction"]] += 1
    cams = geometry()
    for cam in cams:
        zone, = {line["zone_id"] for line in cam["lines"] if line["line_type"] == "boundary"}
        cam.update(zone=zone, rows=[])
    table = rows(report / "windows.csv")
    if len(table) != checks["windows"] or len(table) * 100 != protocol["measured_ticks"]:
        raise ValueError("Incomplete session")
    points, alerts = {}, []
    observed = complete = crossings = 0
    threshold = None
    for number, measured in enumerate(table):
        start = number * 100
        block = json.loads((base / "run35/live" / f"{start}.json").read_bytes())
        if (start != int(measured["start_tick"]) or block["session"] != SESSION
                or set(block["rows"]) != set(CAMERAS) or len(block["hits"]) != int(measured["events"])
                or Counter(map(tuple, block["hits"])) != expected[start]
                or threshold is not None and threshold != block["threshold"]):
            raise ValueError(f"H window mismatch at {start}")
        threshold = block["threshold"]
        counts = Counter((hit[0], hit[-1]) for hit in block["hits"])
        for cam in cams:
            key = cam["name"]
            row = block["rows"][key]
            if (row["start_tick"] != start or row["last"] != start + 99
                    or row["valid_ticks"] != int(measured["valid_ticks"])):
                raise ValueError(f"Misaligned {key} at {start}")
            if row["source_ticks"] == 100:
                if (any(row[d] != counts[key, d] for d in ("IN", "OUT", "FORWARD", "REVERSE"))
                        or row["flow"] != row["FORWARD"] + row["REVERSE"]):
                    raise ValueError(f"H count mismatch for {key} at {start}")
            elif any(row[d] is not None for d in ("IN", "OUT", "FORWARD", "REVERSE", "flow")):
                raise ValueError("Missing camera should not display zero crossings")
            cam["rows"].append(row)
            observed += row["source_ticks"]
        complete += int(measured["valid_ticks"]) == 100
        crossings += len(block["hits"])
        points[start + 99] = block["points"]
        alerts.extend(block["events"])
    if (observed, complete, crossings) != (checks["images"], checks["complete_windows"], checks["events"]):
        raise ValueError("H session totals differ from the published run")
    return dict(cameras=cams, points=points, events=sorted(alerts, key=lambda e: -e["tick"]),
                threshold=threshold, ticks=protocol["measured_ticks"], session=SESSION, counter="H",
                imgsz=protocol["gpu_imgsz"], scores=scores(report), measured=checks,
                photoScore=occupancy_benchmark())


def prepare_photos(runs=RUNS, target=PHOTO_DIR):
    """The H run saved hashes only. Validate every original JPEG before making display copies."""
    hashes = json.loads((runs / H_RUN / "report/run35/previews.json").read_bytes())
    expected = {f"{c}-{t}.jpg" for c in CAMERAS for t in range(99, 21000, 100)}
    if set(hashes) != expected:
        raise ValueError("Incomplete H preview manifest")
    index = target / "hashes.json"
    if index.is_file():
        stored = json.loads(index.read_bytes())
        if (stored["sources"] != hashes or set(stored["photos"]) != expected
                or any(digest(target / name) != value for name, value in stored["photos"].items())):
            raise ValueError("Invalid cached previews")
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(target.parent).free < 130 * 1024**2:
        raise OSError("Need 130 MiB to prepare dashboard thumbnails")
    # Publish the folder only once all 1,470 images are valid.
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staging = Path(tmp) / "photos"
        staging.mkdir()
        saved = {}
        for name, sha in hashes.items():
            content = (runs / G_RUN / "run35/live" / name).read_bytes()
            if hashlib.sha256(content).hexdigest() != sha:
                raise ValueError(f"Wrong preview for {name}")
            frame = cv2.imdecode(np.frombuffer(content, dtype=np.uint8), cv2.IMREAD_COLOR)
            if frame is None or frame.shape[:2] != (540, 960):
                raise ValueError(f"Invalid image for {name}")
            thumb = cv2.resize(frame, (800, 450), interpolation=cv2.INTER_AREA)
            if not cv2.imwrite(str(staging / name), thumb, [cv2.IMWRITE_JPEG_QUALITY, 82]):
                raise OSError(name)
            saved[name] = digest(staging / name)
        (staging / index.name).write_text(json.dumps(dict(sources=hashes, photos=saved)), encoding="utf8")
        staging.rename(target)
    return target


def render(data, photo_base):
    payload = json.dumps(dict(data, photoBase=photo_base), allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    return ((HERE / "plaza.html").read_text(encoding="utf8")
            .replace("/*STYLE*/", (HERE / "plaza.css").read_text(encoding="utf8"))
            .replace("/*APP*/", (HERE / "plaza.js").read_text(encoding="utf8"))
            .replace("/*SESSION*/", payload))


def export(folder):
    """One-click local copy plus a portable, network-free demo."""
    data = build()
    photos = prepare_photos()
    folder.mkdir(parents=True, exist_ok=False)
    relative = Path(os.path.relpath(photos, folder)).as_posix()
    (folder / "Plaza_H.html").write_text(render(data, relative), encoding="utf8")
    with ZipFile(folder / "SE363_Plaza_H.zip", "x") as archive:
        archive.writestr("Plaza_H.html", render(data, "photos"), compress_type=ZIP_DEFLATED)
        for image in sorted(photos.glob("*.jpg")):
            archive.write(image, f"photos/{image.name}", compress_type=ZIP_STORED)
    print(data["session"], data["scores"]["test"], folder)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, help="New output directory for the local HTML and portable ZIP")
    export(cli.parse_args().folder)
