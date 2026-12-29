"""Detection-only predictor for the local Plaza worker (dynamic and graph)."""
from ultralytics.models.yolo.detect.predict import DetectionPredictor
from ultralytics.utils import nms
import torch


@torch.inference_mode()
def warmup_nms(predictor, frames):
    """Run suppression on synthetic overlapping boxes, never on a future tick."""
    img = predictor.preprocess(frames)
    category = predictor.args.classes[0]
    raw = img.new_zeros((len(frames), 4 + len(predictor.model.names), 8))
    raw[:, :4, :2] = img.new_tensor([[100], [100], [32], [32]])
    raw[:, 4 + category, :2] = img.new_tensor([.99, .95])
    if getattr(predictor.model, "end2end", False):
        # Already filtered BNC outputs do not need suppression.
        return
    results = predictor.postprocess(raw, img, frames)
    if any(len(r.boxes.data.cpu()) != 1 for r in results):
        raise RuntimeError("Unexpected result during NMS warmup")


class CompleteBatchPredictor(DetectionPredictor):
    def postprocess(self, preds, img, orig_imgs, **kwargs):
        # Ultralytics stops its loop on a wall-clock deadline and supplies empty
        # results for the remaining cameras. Never pass such zeros to ByteTrack.
        if self.args.task != "detect" or not isinstance(orig_imgs, list):
            raise ValueError("Expected a local list of detection frames")
        boxes = nms.non_max_suppression(
            preds, self.args.conf, kwargs.pop("iou", self.args.iou), self.args.classes,
            self.args.agnostic_nms, max_det=self.args.max_det, max_time_img=float("inf"),
            end2end=getattr(self.model, "end2end", False),
        )
        if len(boxes) != len(orig_imgs) or len(self.batch[0]) != len(orig_imgs):
            raise ValueError("Incomplete detection batch")
        return self.construct_results(boxes, img, orig_imgs, **kwargs)
