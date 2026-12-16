"""Generate unreviewed YOLO labels from two detectors. Never write to labels/."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path

import cv2
import numpy as np

DEFAULT = Path("data/own_data/plaza_01/session_001/annotations/yolo26n_v1")
SPECS = {"yolo11s": 1536, "yolo26n": 1920}


def overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    inter = max(0, w) * max(0, h)
    return inter / ((a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - inter)


def combine(first, second):
    # Resolve strong pairs first. Keep unmatched boxes for review only above a higher cutoff.
    candidates = sorted(((overlap(a, b), i, j) for i, a in enumerate(first)
                         for j, b in enumerate(second)), reverse=True)
    used_a, used_b, merged = set(), set(), []
    for iou, i, j in candidates:
        if iou < .48:
            break
        if i in used_a or j in used_b:
            continue
        a, b = first[i], second[j]
        used_a.add(i)
        used_b.add(j)
        if max(a[4], b[4]) < .20:
            continue
        coords = [(a[k]*a[4]+b[k]*b[4])/(a[4]+b[4]) for k in range(4)]
        merged.append((coords, (a[4]+b[4])/2, "both"))
    for name, boxes, used in zip(SPECS, (first, second), (used_a, used_b)):
        merged.extend((b[:4], b[4], name) for i, b in enumerate(boxes) if i not in used and b[4] >= .34)
    result = []
    for rect, score, model in sorted(merged, key=lambda v: (v[2] == "both", v[1]), reverse=True):
        if rect[2]-rect[0] < 3 or rect[3]-rect[1] < 3:
            continue
        if any(overlap(rect, p["xyxy"]) > .72 for p in result):
            continue
        result.append(dict(xyxy=[round(v, 2) for v in rect], score=round(score, 4), model=model))
    for p in result:
        p["check"] = (p["score"] < .50 or p["model"] != "both" or
                      any(q is not p and overlap(p["xyxy"], q["xyxy"]) > .42 for q in result))
    return sorted(result, key=lambda b: (not b["check"], b["score"]))


def predict(root, rows, name, size, device):
    from ultralytics import YOLO
    weights = Path("artifacts/models") / (name+".pt")
    if not weights.is_file():
        raise FileNotFoundError(weights)
    model = YOLO(str(weights))
    if model.names[0] != "person":
        raise ValueError("Unexpected class map")
    cache = root/"ai_drafts"/"predictions"
    cache.mkdir(parents=True, exist_ok=True)
    output = {}
    for start in range(0, len(rows), 2):
        batch = rows[start:start+2]
        images = []
        for r in batch:
            data = (root/r["file"]).read_bytes()
            img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            if sha256(data).hexdigest() != r["sha256"] or img.shape != (1080, 1920, 3):
                raise ValueError(r["file"])
            images.append(img)
        results = model.predict(images, device=device, imgsz=size, conf=.12, iou=.6, classes=[0],
                                rect=True, quantize=32 if device == "cpu" else 16, verbose=False)
        for r, boxes in zip(batch, results, strict=True):
            output[r["file"]] = boxes.boxes.data.cpu().numpy().tolist()
        if len(output) % 40 == 0:
            print(name, len(output), "frames", sum(map(len, output.values())), "boxes", flush=True)
    (cache/(name+".json")).write_text(json.dumps(output, allow_nan=False), encoding="utf8")
    return output


def generate(root, device):
    import torch
    import ultralytics
    from annotation.people_store import encode, manifest
    rows = manifest(root)
    dest = root/"ai_drafts"
    if (dest/"index.json").exists():
        raise FileExistsError("Drafts already exist. Use a separate dataset copy to regenerate.")
    torch.set_num_threads(3)
    cv2.setNumThreads(1)
    print(torch.__version__, torch.cuda.get_device_name(0) if device != "cpu" else device, flush=True)
    outputs = [predict(root, rows, name, size, device) for name, size in SPECS.items()]
    summary, proposals = [], {}
    for r in rows:
        key = Path(r["file"]).stem
        boxes = combine(*(output[r["file"]] for output in outputs))
        if not boxes:
            raise ValueError(f"No proposals for {key}")
        proposals[key] = boxes
        file = dest/"labels"/r["split"]/(key+".txt")
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_text(encode([b["xyxy"] for b in boxes]), encoding="utf8")
        summary.append(dict(file=r["file"], camera=r["camera"], split=r["split"], boxes=len(boxes),
                            both=sum(b["model"] == "both" for b in boxes),
                            check=sum(b["check"] for b in boxes), status="unreviewed"))
    with (dest/"counts.csv").open("w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, fieldnames=summary[0])
        w.writeheader()
        w.writerows(summary)
    meta = dict(ultralytics=ultralytics.__version__, torch=str(torch.__version__), models=SPECS,
                weights={k: sha256((Path("artifacts/models")/(k+".pt")).read_bytes()).hexdigest() for k in SPECS},
                manifest=sha256((root/"manifest.csv").read_bytes()).hexdigest(), proposals=proposals)
    (dest/"index.json").write_text(json.dumps(meta, ensure_ascii=False, allow_nan=False), encoding="utf8")
    print("Saved", len(rows), "images", sum(map(len, proposals.values())), "proposals")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT)
    parser.add_argument("--device", default="0")
    args = parser.parse_args()
    generate(args.root, args.device)
