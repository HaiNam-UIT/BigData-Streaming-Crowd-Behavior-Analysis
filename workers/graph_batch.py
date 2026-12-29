"""Optional fixed-size GPU replay for the synchronized YOLO26 batch."""
from __future__ import annotations

import torch


class GraphBatch:
    """Use only after the normal detector warmup, on the inference thread."""

    @torch.inference_mode()
    def __init__(self, predictor, frames):
        self.predictor = predictor
        self.shapes = tuple(frame.shape for frame in frames)
        self.batch = predictor.batch
        self.input = predictor.preprocess(frames)
        if not self.input.is_cuda or self.input.dtype != torch.float16:
            raise ValueError("GraphBatch requires the CUDA FP16 worker")

        def forward():
            result = predictor.model(self.input)
            return result[0] if isinstance(result, (tuple, list)) else result

        stream = torch.cuda.Stream()
        stream.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(stream):
            for _ in range(3):
                example = forward()
        torch.cuda.current_stream().wait_stream(stream)
        if example.ndim != 3 or example.shape[0] != len(frames):
            raise ValueError(f"Unexpected YOLO output shape {example.shape}")
        self.graph = torch.cuda.CUDAGraph()
        with torch.cuda.graph(self.graph, stream=stream):
            self.output = forward()

    def compatible(self, frames):
        return tuple(frame.shape for frame in frames) == self.shapes

    @torch.inference_mode()
    def predict(self, frames):
        if not self.compatible(frames):
            raise ValueError("Unexpected graph input")
        p = self.predictor
        batch = p.preprocess(frames)
        if batch.shape != self.input.shape or batch.dtype != self.input.dtype:
            raise ValueError("Preprocessing shape or precision changed")
        self.input.copy_(batch)
        self.graph.replay()
        # Use the detector's own postprocessor, including its configured NMS on CUDA.
        results = self.output.clone()
        previous = p.batch
        try:
            p.batch = self.batch
            return p.postprocess(results, self.input, frames)
        finally:
            p.batch = previous
