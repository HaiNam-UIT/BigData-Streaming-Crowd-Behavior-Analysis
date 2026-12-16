"""Train a separate person detector. Never replace the Plaza checkpoint."""
import argparse
import json
from pathlib import Path


def run(data, weights, out, epochs=30, size=960, batch=4, device="cpu"):
    from ultralytics import YOLO

    if not weights.is_file() or not data.is_file():
        raise FileNotFoundError(f"Need {weights} and {data}")
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    common = dict(data=str(data.resolve()), imgsz=size, batch=batch, device=device,
                  workers=0, project=str(out), plots=False, seed=363, max_det=500,
                  iou=0.7, verbose=False)
    model = YOLO(str(weights))
    model.train(**common, name="fine_tune", epochs=epochs, patience=8, freeze=10,
                optimizer="AdamW", lr0=0.0005, mosaic=0, mixup=0, amp=False)
    best = Path(model.trainer.best)
    report = {}
    for name, checkpoint in [("pretrained", weights), ("fine_tuned", best)]:
        detector = YOLO(str(checkpoint))
        if detector.names[0] != "person":
            raise ValueError("Expected person at class 0")
        metrics = detector.val(**common, split="test", name=name, conf=.001, classes=[0],
                               save_json=False, single_cls=False)
        # Class zero only. COCO may also predict other classes.
        if 0 not in metrics.box.ap_class_index:
            raise ValueError("Missing person metrics")
        idx = list(metrics.box.ap_class_index).index(0)
        p, r, ap50, ap = metrics.box.class_result(idx)
        report[name] = dict(precision=float(p), recall=float(r), AP50=float(ap50),
                            AP50_95=float(ap), inference_ms=float(metrics.speed["inference"]))
    (out / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=Path("artifacts/runs/train_v1/mot/mot.yaml"))
    p.add_argument("--weights", type=Path, default=Path("artifacts/models/yolo11n.pt"))
    p.add_argument("--out", type=Path, default=Path("artifacts/runs/train_v1/detection"))
    p.add_argument("--epochs", type=int, default=30)
    p.add_argument("--size", type=int, default=960)
    p.add_argument("--batch", type=int, default=4)
    p.add_argument("--device", default="cpu")
    run(**vars(p.parse_args()))
