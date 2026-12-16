"""Per-worker detection metrics. No images or identifiers are retained."""

from collections import Counter, deque
from contextlib import contextmanager
from threading import Lock
from time import perf_counter

import numpy as np
from starlette.datastructures import MutableHeaders


class Metrics:
    def __init__(self, capacity=2048):
        self.lock = Lock()
        self.started = perf_counter()
        self.waiting = self.peak_waiting = self.busy = self.frames = 0
        self.status = Counter()
        self.samples = deque(maxlen=capacity)

    @contextmanager
    def acquire(self, predictor_lock, sample):
        start = perf_counter()
        with self.lock:
            queued = self.busy or self.waiting
            self.waiting += 1
            self.peak_waiting = max(self.peak_waiting, self.waiting if queued else 0)
            sample["ahead"] = self.waiting - 1 + self.busy
        with predictor_lock:
            with self.lock:
                self.waiting -= 1
                self.busy = 1
            sample["queue"] = (perf_counter() - start) * 1000
            try:
                yield
            finally:
                with self.lock:
                    self.busy = 0

    def record(self, status, sample):
        with self.lock:
            self.status[str(status)] += 1
            if status == 200 and "frames" in sample:
                self.frames += sample["frames"]
                self.samples.append(sample.copy())

    def snapshot(self):
        with self.lock:
            elapsed = perf_counter() - self.started
            data = dict(uptime_s=elapsed, frames_total=self.frames,
                        fps_since_start=self.frames / elapsed if elapsed else 0,
                        requests_by_status=dict(self.status), waiting=self.waiting,
                        peak_waiting=self.peak_waiting, busy=self.busy)
            samples = list(self.samples)
        data["recent_requests"] = len(samples)
        data["capacity"] = self.samples.maxlen
        data["latency_ms"] = {}
        if samples:
            for stage in ("queue", "decode", "infer", "server"):
                p50, p95 = np.percentile([s[stage] for s in samples], [50, 95])
                data["latency_ms"][stage] = {"p50": float(p50), "p95": float(p95)}
        return data


class DetectionTiming:
    """Measure from ASGI entry to headers, including parsing and validation."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or scope["method"] != "POST"
                or scope["path"] not in ("/detect", "/detect/batch")):
            return await self.app(scope, receive, send)
        start = perf_counter()
        sample = scope.setdefault("state", {})["timing"] = {}
        metrics = scope["app"].state.metrics
        status = 500

        async def timed_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                sample["server"] = (perf_counter() - start) * 1000
                headers = MutableHeaders(scope=message)
                headers["Server-Timing"] = ", ".join(
                    f"{key};dur={sample[key]:.4f}" for key in ("queue", "decode", "infer", "server")
                    if key in sample
                )
                headers["X-Requests-Ahead"] = str(sample.get("ahead", 0))
            await send(message)

        try:
            await self.app(scope, receive, timed_send)
        finally:
            metrics.record(status, sample)
