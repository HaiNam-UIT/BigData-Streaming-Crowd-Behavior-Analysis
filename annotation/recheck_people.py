"""Multi-view checks for Plaza person drafts. Never modify the AI originals."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import cv2
import numpy as np

from annotation.people_store import People, W, H, atomic, encode
from annotation.suggest_people import DEFAULT, overlap

RUN = Path("artifacts/runs/boxaudit")
# name, horizontal flip, image size, use overlapping tiles
VIEWS = {
    "flip11": ("yolo11s", True, 1920, False),
    "flip26": ("yolo26n", True, 1536, False),
    "third": ("yolo11n", False, 1792, False),
    "tiles11": ("yolo11s", False, 1440, True),
    "tiles26": ("yolo26n", True, 1440, True),
}


def windows(tiled):
    if not tiled:
        return [(0, 0, W, H)]
    return [(x, 0, x+800, 576) for x in (0, 560, 1120)]


def scan(db, out, device):
    import torch
    from ultralytics import YOLO
    torch.set_num_threads(3)
    cv2.setNumThreads(1)
    keys = list(db.rows)
    for view, (name, flip, size, tiled) in VIEWS.items():
        path = out/(view+".json")
        meta = {k: r["sha256"] for k,r in db.rows.items()}
        if path.exists():
            if json.loads(path.read_text())["inputs"] != meta:
                raise ValueError("Mismatched run directory")
            continue
        model = YOLO(str(Path("artifacts/models")/(name+".pt")))
        assert model.names[0] == "person"
        output = {k: [] for k in keys}
        for offset in range(0, len(keys), 2):
            batch = []
            for k in keys[offset:offset+2]:
                im = cv2.imdecode(np.frombuffer(db.image(k), np.uint8), 1)
                assert im.shape[:2] == (H, W)
                for x,y,u,v in windows(tiled):
                    crop = im[y:v, x:u]
                    batch.append((k,x,y,u,v,cv2.flip(crop,1) if flip else crop))
            for j in range(0, len(batch), 2):
                chunk = batch[j:j+2]
                results = model.predict([r[-1] for r in chunk], device=device, imgsz=size,
                                        classes=[0], conf=.11, iou=.65, rect=True,
                                        quantize=32 if device == "cpu" else 16, verbose=False)
                for (k,x,y,u,v,_), res in zip(chunk, results, strict=True):
                    for a,b,c,d,s,_ in res.boxes.data.cpu().numpy().tolist():
                        if flip:
                            a,c = u-x-c,u-x-a
                        if (x and a<6) or (u<W and c>u-x-6) or (v<H and d>v-y-6):
                            continue
                        if c-a<4 or d-b<6:
                            continue
                        output[k].append([round(n,4) for n in (a+x,b+y,c+x,d+y,s)])
            if (offset+2) % 70 == 0:
                print(view, offset+2, sum(map(len,output.values())), flush=True)
        atomic(path, json.dumps(dict(inputs=meta, boxes=output),allow_nan=False))
        del model
        torch.cuda.empty_cache()


def fuse(votes):
    arr = np.asarray(list(votes.values()))
    return np.round(np.average(arr[:,:4], axis=0, weights=arr[:,4]), 2).tolist()


def group_views(views):
    # At most one vote per view, including the overlap between two adjacent tiles.
    clusters = []
    ordered = sorted(((b[4], name, b) for name, boxes in views.items() for b in boxes),
                     reverse=True)
    for score, name, box in ordered:
        iou, i = max(((overlap(box, c["rect"]), i) for i,c in enumerate(clusters)),
                     default=(0, -1))
        if iou >= .48:
            c = clusters[i]
            if name not in c["votes"]:
                c["votes"][name] = box
                c["rect"] = fuse(c["votes"])
        else:
            clusters.append(dict(rect=box[:4], votes={name: box}))
    for c in clusters:
        scores = [b[4] for b in c["votes"].values()]
        c.update(n=len(scores), mean=round(sum(scores)/len(scores),3), peak=max(scores))
    return clusters


def compare(ai, clusters):
    edges = sorted(((overlap(a["xyxy"], c["rect"]), i, j)
                    for i,a in enumerate(ai) for j,c in enumerate(clusters)), reverse=True)
    matched, taken = {}, set()
    for iou, i, j in edges:
        if iou < .40:
            break
        if i not in matched and j not in taken:
            matched[i] = j
            taken.add(j)
    return matched, [j for j in range(len(clusters)) if j not in taken]


def other_iou(rect, boxes):
    return max((overlap(rect, b) for b in boxes), default=0.)


def gather(db, out):
    inputs = {k: row["sha256"] for k,row in db.rows.items()}
    views = {}
    for view in VIEWS:
        data = json.loads((out/(view+".json")).read_text())
        if data["inputs"] != inputs:
            raise ValueError("Cached detections do not match current dataset")
        views[view] = data["boxes"]
    records = []
    for key, ai in db.ai.items():
        clusters = group_views({v:d[key] for v,d in views.items()})
        matched, extras = compare(ai, clusters)
        old = [b["xyxy"] for b in ai]
        for i,a in enumerate(ai):
            c = clusters[matched[i]] if i in matched else dict(n=0, mean=0, peak=0, votes={},rect=old[i])
            records.append(dict(key=key, idx=i, rect0=old[i], score=a["score"], model=a["model"],
                                check=a["check"], near=other_iou(old[i],old[:i]+old[i+1:]),
                                iou=overlap(old[i],c["rect"]), **c))
        for j in extras:
            c = clusters[j]
            records.append(dict(key=key, idx=-1, near=other_iou(c["rect"],old), **c))
    atomic(out/"records.json",json.dumps(records,allow_nan=False))
    return records


def coverage(a,b):
    inter = max(0,min(a[2],b[2])-max(a[0],b[0])) * max(0,min(a[3],b[3])-max(a[1],b[1]))
    return inter/min((a[2]-a[0])*(a[3]-a[1]),(b[2]-b[0])*(b[3]-b[1]))


def refine(r):
    # Move a side only if multiple additional views agree. Retain small variations.
    if r["n"] < 3 or r["mean"] < .30 or not .6 <= r["iou"] < .92:
        return r["rect0"]
    old = np.array(r["rect0"])
    arr = np.array(list(r["votes"].values()))[:,:4]
    med = np.median(arr, axis=0)
    extent = np.tile(old[2:]-old[:2],2)
    change = np.abs(med-old)
    agree = (np.abs(arr-med) <= np.maximum(2,extent*.055)).sum(axis=0)
    move = ((agree >= max(3,r["n"]-1)) & (change >= np.maximum(3,extent*.075))
            & (change < extent*.40))
    new = np.where(move,med,old).round(2).tolist()
    return new if overlap(new,r["rect"])>r["iou"] else r["rect0"]


def correct(ai, rows, edits):
    actions, boxes = [], []
    def keep(box, op, index=None):
        actions.append(dict(op=op, index=index, box=box))
        if box is not None:
            boxes.append(box)
    for i, b in enumerate(ai):
        r = rows[i]
        if r["rect0"] != b["xyxy"]:
            raise ValueError("Review references a different draft")
        if str(i) in edits["drop"]:
            keep(None,edits["drop"][str(i)],i)
            continue
        rect = edits["replace"].get(str(i),refine(r))
        if rect!=r["rect0"] and str(i) not in edits["replace"]:
            others = boxes+[p["xyxy"] for p in ai[i+1:]]
            if other_iou(rect,others)>.55:
                rect = r["rect0"]
        keep(rect,"adjust" if rect!=r["rect0"] else "keep",i)
    for rect in edits["add"]:
        if other_iou(rect, boxes) >= .37 or any(coverage(rect,b) > .68 for b in boxes):
            continue
        keep(rect,"add")
    encode(boxes)
    return boxes, actions


def prepare(db, out, decisions):
    import csv
    from io import StringIO
    reviewed = json.loads(decisions.read_text(encoding="utf8"))
    digest = sha256((db.root/"ai_drafts/index.json").read_bytes()).hexdigest()
    if digest != reviewed["digest"] or db.rows.keys()!=reviewed["review"].keys():
        raise ValueError("Decisions do not match the AI drafts")
    records = json.loads((out/"records.json").read_text())
    grouped = {k:{} for k in db.rows}
    for r in records:
        if r["idx"]>=0:
            grouped[r["key"]][r["idx"]] = r
    result = {}
    summary = []
    for key,row in db.rows.items():
        db.image(key)
        boxes, actions = correct(db.ai[key],grouped[key],reviewed["review"][key])
        removed = sum(a["box"] is None for a in actions)
        added = sum(a["op"]=="add" for a in actions)
        adjusted = sum(a["op"]=="adjust" for a in actions)
        overlaps = [(i+1,j+1) for i,a in enumerate(boxes) for j,b in enumerate(boxes[:i])
                    if overlap(a,b)>.5]
        weak = [i+1 for i,a in enumerate(a for a in actions if a["box"] is not None)
                if a["index"] is not None and grouped[key][a["index"]]["n"]<=1]
        # Highlight the most difficult images without implying that other images were approved.
        flags = []
        if overlaps:
            flags.append("Chồng lấn " + ", ".join(f"#{j}/#{i}" for i,j in overlaps))
        if weak:
            flags.append("Ít bằng chứng " + ", ".join(f"#{i}" for i in weak))
        note = f"AI rà lần 2 · Thêm {added}, bỏ {removed}, chỉnh {adjusted}. "
        note += ". ".join(flags)
        status = "flagged" if flags else "draft"
        result[key] = dict(boxes=boxes,actions=actions,note=note,status=status)
        summary.append(dict(key=key,camera=row["camera"],split=row["split"],before=len(db.ai[key]),
                            added=added,removed=removed,adjusted=adjusted,after=len(boxes),
                            status=status,notes=note))
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(summary[0]))
    writer.writeheader()
    writer.writerows(summary)
    atomic(out/"changes.csv","\ufeff"+buffer.getvalue())
    atomic(out/"changes.json",json.dumps(result,ensure_ascii=False,allow_nan=False))
    for k,doc in result.items():
        atomic(out/"labels"/db.rows[k]["split"]/(k+".txt"),encode(doc["boxes"]))
    return result


def publish(db, result, url):
    # Use the running editor's lock and revision check to avoid overwriting any user edits.
    import httpx
    with httpx.Client(base_url=url,trust_env=False,headers={"X-Plaza":"review"}) as client:
        items = client.get("/api/items").raise_for_status().json()
        if {r["key"] for r in items} != db.rows.keys():
            raise ValueError("Wrong review server")
        for k,doc in result.items():
            if db.current(k)["revision"]!=0:
                print("Kept existing work:",k)
                continue
            payload = dict(revision=0,boxes=doc["boxes"],status=doc["status"],
                           reviewer="automated_model_review",note=doc["note"])
            res = client.post("/api/items/"+k,json=payload)
            if res.status_code==409:
                print("Concurrent change:",k)
                continue
            res.raise_for_status()
            if db.current(k)["boxes"]!=doc["boxes"]:
                raise ValueError("Server is not using the expected data directory")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=DEFAULT)
    parser.add_argument("--out",type=Path,default=RUN)
    parser.add_argument("--device",default="0")
    parser.add_argument("--decisions",type=Path)
    parser.add_argument("--publish",action="store_true")
    args=parser.parse_args()
    db=People(args.root)
    args.out.mkdir(parents=True,exist_ok=True)
    if args.decisions:
        result=prepare(db,args.out,args.decisions)
        if args.publish:
            publish(db,result,"http://127.0.0.1:8510")
    else:
        scan(db,args.out,args.device)
        gather(db,args.out)
