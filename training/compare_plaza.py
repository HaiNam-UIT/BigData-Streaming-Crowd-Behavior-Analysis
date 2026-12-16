"""Compare two frozen YOLO26 models on the identical Plaza V7 person test split."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from training.plaza_finetune import validate_snapshot

THRESHOLD = 0.30


def summarize(items):
    """Pool detections before calculating AP. Use fixed confidence for counts and F1."""
    from ultralytics.utils.metrics import ap_per_class

    scores = np.concatenate([x["scores"] for x in items])
    matches = np.concatenate([x["tp"] for x in items])
    targets = sum(x["gt"] for x in items)
    ap = ap_per_class(matches, scores, np.zeros(len(scores)), np.zeros(targets))[5][0]
    selected = scores >= THRESHOLD
    tp = int(matches[selected, 0].sum())
    predicted = int(selected.sum())
    errors = np.array([x["count"] - x["gt"] for x in items])
    return dict(images=len(items), gt=targets, predicted=predicted, tp=tp, fp=predicted-tp,
                fn=targets-tp, precision=tp/max(predicted, 1), recall=tp/targets,
                f1=2*tp/(predicted+targets), AP50=float(ap[0]), AP75=float(ap[5]),
                AP50_95=float(ap.mean()), MAE=float(np.abs(errors).mean()),
                RMSE=float(np.sqrt(np.mean(errors**2))), bias=float(errors.mean()))


def evaluate(weights, name, settings, expected, output):
    from ultralytics import YOLO
    from ultralytics.models.yolo.detect.val import DetectionValidator
    from ultralytics.utils import nms

    records = {}

    class PersonValidator(DetectionValidator):
        def postprocess(self, preds):
            # Filter before NMS and max_det so other COCO classes cannot consume the person budget.
            if self.end2end:
                raise ValueError("Both models must use the NMS head")
            people = nms.non_max_suppression(
                preds, self.args.conf, self.args.iou, classes=[0], multi_label=True, max_det=self.args.max_det
            )
            return [dict(bboxes=x[:, :4], conf=x[:, 4], cls=x[:, 5], extra=x[:, 6:]) for x in people]

        def _process_batch(self, preds, batch):
            result = super()._process_batch(preds, batch)
            key = Path(batch["im_file"]).stem
            if key in records or key not in expected or len(batch["cls"]) != expected[key]["count"]:
                raise ValueError(f"Test set mismatch: {key}")
            scores = preds["conf"].float().cpu().numpy()
            records[key] = dict(key=key, camera=expected[key]["camera"], gt=len(batch["cls"]),
                                scores=scores, tp=result["tp"], count=int((scores >= THRESHOLD).sum()),
                                boxes=self.scale_preds(preds, batch)["bboxes"].float().cpu().numpy())
            return result

    model = YOLO(str(weights.resolve()))
    if model.names[0] != "person":
        raise ValueError("Expected class 0 = person")
    metrics = model.val(validator=PersonValidator, name=name, project=str(output.resolve()), **settings)
    if records.keys() != expected.keys():
        raise ValueError("The test image list changed")
    results = []
    for camera in ["ALL", *sorted({r["camera"] for r in records.values()})]:
        items = [r for r in records.values() if camera == "ALL" or r["camera"] == camera]
        results.append(dict(model=name, camera=camera, **summarize(items)))
    if not np.allclose([metrics.box.map50, metrics.box.map], [results[0]["AP50"], results[0]["AP50_95"]]):
        raise ValueError("Pooled AP differs from validator")
    np.savez_compressed(output / f"{name}.npz", **{
        k: np.column_stack([v["boxes"], v["scores"], v["tp"]]) for k, v in records.items()
    })
    details = []
    for r in records.values():
        hits = int(r["tp"][r["scores"] >= THRESHOLD, 0].sum())
        details.append(dict(model=name, key=r["key"], camera=r["camera"], gt=r["gt"],
                            predicted=r["count"], tp=hits, fp=r["count"]-hits, fn=r["gt"]-hits))
    return results, details, dict(metrics.speed)


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def compare(run, pretrained, data, output):
    meta = json.loads((run / "run.json").read_bytes())
    if sha256(pretrained.read_bytes()).hexdigest() != meta["weights_sha256"]:
        raise ValueError("Pretrained weights differ from training initialization")
    if sha256((data / "lock.json").read_bytes()).hexdigest() != meta["lock_sha256"]:
        raise ValueError("Dataset differs from training snapshot")
    lock = validate_snapshot(data)
    expected = {k: r for k, r in lock["items"].items() if r["split"] == "test"}
    checkpoints = {"pretrained": pretrained, "fine_tuned": run / "fine_tune/weights/best.pt"}
    settings = dict(data=str((data / "data.yaml").resolve()), split="test", imgsz=meta["config"]["imgsz"],
                    batch=2, rect=True, classes=[0], single_cls=False, max_det=500, workers=0,
                    conf=0.001, iou=0.7, device=0, plots=False, save_json=False, verbose=False,
                    seed=363, augment=False, nms=True)
    report = dict(lock_sha256=meta["lock_sha256"], human_review=lock["human_review"],
                  settings=settings, confidence_for_counts=THRESHOLD, match_iou=0.5,
                  weights={k: sha256(p.read_bytes()).hexdigest() for k, p in checkpoints.items()},
                  speed_ms_per_image={}, metrics=[], test_keys=sorted(expected))
    output.mkdir(parents=True, exist_ok=False)
    details = []
    for name, weights in checkpoints.items():
        rows, per_image, speed = evaluate(weights, name, settings, expected, output)
        report["metrics"].extend(rows)
        report["speed_ms_per_image"][name] = speed
        details.extend(per_image)
        print(rows[0])
    write_csv(output / "comparison.csv", report["metrics"])
    write_csv(output / "per_image.csv", details)
    (output / "metrics.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--pretrained", type=Path, default=Path("artifacts/models/yolo26n.pt"))
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    compare(**vars(p.parse_args()))
