"""Audit GD3 trials against Kafka, Spark, SQL and Parquet. All durations are wall-clock ms."""

import argparse
from bisect import bisect_right
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
from statistics import mean

import numpy as np

from evaluation.check_camera_events import check as check_worker
from evaluation.check_spark_stream import verify as check_spark
from evaluation.check_storage import check as check_storage


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def distribution(values):
    if not values:
        return None
    return {k: round(float(v), 2) for k, v in zip(("p50", "p95", "max"), np.percentile(values, [50, 95, 100]))}


def queue(receipts):
    """Reconstruct per-session application lag, including librdkafka prefetch."""
    arrivals = sorted(r[4] for r in receipts)
    polls = sorted(r[5] for r in receipts)
    if not arrivals or min(arrivals) <= 0 or any(r[5] < r[4] for r in receipts):
        raise ValueError("Unavailable Kafka CreateTime or clock skew")
    lags = [bisect_right(arrivals, t) - bisect_right(polls, t) for t in arrivals]
    return dict(peak_records=max(lags), at_last_publish=lags[-1],
                drained_ms=polls[-1] - arrivals[-1], wait_ms=distribution([r[5]-r[4] for r in receipts]))


def output_timings(path, metadata, sent, by_frame):
    # GD3.6 includes source events in the updated window. A crossing can appear
    # in several revisions. Count only the first batch that committed it.
    seen = {}
    snapshots = {}
    for key, at in sorted(metadata["saved_ms"].items(), key=lambda pair: int(pair[0])):
        folder = path / "spark" / "updates" / f"{int(key):012d}"
        for part in folder.glob("part-*.json"):
            with part.open(encoding="utf8") as stream:
                for row in map(json.loads, stream):
                    cam = row["camera_id"]
                    for hit in row["hits"]:
                        source = (cam, hit["frame_id"])
                        identity = (*source, hit["line_id"], hit["track_id"])
                        seen.setdefault(identity, at - by_frame[source])
                    for metric in row["metrics"]:
                        end = metric["window_end"]
                        dt = datetime.fromisoformat(end)
                        second = (dt - datetime(1970, 1, 1, tzinfo=dt.tzinfo)).total_seconds()
                        snapshots.setdefault((cam, end), at - sent[round(second * 10) - 1, cam])
    return seen, snapshots


def report(path):
    info = load(path / "trial.json")
    worker = path / "worker"
    delivery = load(path / "delivery.json")
    summary = load(worker / "summary.json")
    trace = load(worker / "timing.json")
    ticks = trace["ticks"]
    receipts = trace["receipts"]
    count = info["cameras"]
    expected = info["ticks"] * count
    if (delivery["fps"] != 10 or delivery["speed"] != 1 or info["start"] != delivery["start_tick"]
            or info["session"] != delivery["session_id"] or delivery["cameras"] != summary["session"]["cameras"]
            or expected != len(receipts) or expected != delivery["delivered"] or len(ticks) != info["ticks"]
            or len(set((r[2], r[3]) for r in receipts)) != expected or summary["duplicates"]
            or summary["session"]["session_id"] != delivery["session_id"]):
        raise ValueError("Input or offset mismatch")
    sent = {(tick, cam): created for tick, cam, _, _, created, _ in receipts}
    start = min(sent.values())
    end = ticks[-1]["done_ms"]
    by_frame, hashes = {}, hashlib.sha256()
    with (worker / "frames.jsonl").open(encoding="utf8") as stream:
        for row in map(json.loads, stream):
            if row["frame_id"] is not None:
                by_frame[row["camera_id"], row["frame_id"]] = sent[row["tick"], row["camera_id"]]
            del row["session_id"]
            hashes.update(json.dumps(row, sort_keys=True).encode())
    audit = check_worker(worker)
    cameras = audit["cameras"]
    if len(cameras) != count or len(by_frame) != audit["frames"]["images"] or len(sent) != expected:
        raise ValueError("Incomplete input")
    latency = [tick["done_ms"] - sent[tick["tick"], cam] for tick in ticks for cam in cameras]
    host = [(cpu, mem) for t, cpu, mem in info["resources"] if start <= t <= end]
    gpu = []
    unavailable_gpu_samples = 0
    for line in (path / "gpu.log").read_text().splitlines():
        stamp, usage, memory = line.split(", ")
        if start <= datetime.strptime(stamp, "%Y/%m/%d %H:%M:%S.%f").timestamp()*1000 <= end:
            # Some Windows drivers briefly return this string on device wake-up.
            # Keep the raw log and disclose gaps rather than treating them as idle.
            if usage == "[Unknown Error]" or memory == "[Unknown Error]":
                unavailable_gpu_samples += 1
                continue
            gpu.append((int(usage), int(memory)))
    if not host or not gpu:
        raise ValueError("No CPU/GPU samples")
    result = dict(session=info["session"], mode=info["mode"], count=count, ticks=len(ticks),
                  start_tick=info["start"], cameras=list(cameras), model=summary["model"],
                  images=len(by_frame), missing=expected-len(by_frame), target_fps=count * 10,
                  producer_s=round(delivery["elapsed_s"], 3), worker_s=round(summary["elapsed_s"], 3),
                  fps=round(len(by_frame)/summary["elapsed_s"], 2), backlog=queue(receipts),
                  worker_latency_ms=distribution(latency), tick_ms=distribution([r["service_ms"] for r in ticks]),
                  first_tick_ms=round(ticks[0]["service_ms"], 2),
                  prepare_ms=distribution([r["prepare_ms"] for r in ticks]),
                  http_ms=distribution([r["http_ms"] for r in ticks]),
                  tail_ms=end-max(sent.values()), cpu_mean=round(mean(x[0] for x in host), 1),
                  available_ram_min_mib=min(x[1] for x in host), gpu_mean=round(mean(x[0] for x in gpu), 1),
                  vram_max_mib=max(x[1] for x in gpu), gpu_samples=len(gpu), cpu_samples=len(host),
                  events=audit["verified"], per_camera=cameras, tracking_sha256=hashes.hexdigest())
    if unavailable_gpu_samples:
        result["unavailable_gpu_samples"] = unavailable_gpu_samples
    if info["mode"] != "worker":
        progress = load(path / "spark" / "progress.jsonl")
        batches = [b for b in progress["batches"] if b["updated"]]
        if not batches or sum(b["dropped"] for b in progress["batches"]):
            raise ValueError("Unexpected empty or expired batches")
        result["spark_ms"] = distribution([b["duration_ms"] for b in batches])
        result["spark_batches"] = len(batches)
        last_saved = max(info["saved_ms"][str(b["id"])] for b in batches)
        result["last_saved_ms"] = last_saved - max(sent.values())
        result["pipeline_ms"] = last_saved - start
        result["pipeline_fps"] = round(len(by_frame) * 1000 / result["pipeline_ms"], 2)
        if info["mode"] == "full":
            db = check_storage(path / "spark", summary)
            hits, metrics = output_timings(path, info, sent, by_frame)
            if len(hits) != db["source_rows"]["zone_crossings"] or len(metrics) != db["source_rows"]["camera_metrics"]:
                raise ValueError("Missing commit timestamp")
            result.update(windows=db["sql_windows"], versions=db["parquet_versions"],
                          crossing_ms=distribution(list(hits.values())), metric_ms=distribution(list(metrics.values())))
        else:
            result["windows"] = check_spark(path / "spark", summary)["windows"]
    return result


def check_matrix(runs):
    """Reject incomplete or incomparable rounds. Report result drift separately from performance."""
    expected = Counter((r, mode, count) for r in ("r1", "r2")
                       for mode in ("full", "spark", "worker")
                       for count in ((1, 3, 7) if mode == "full" else (7,)))
    if Counter((r["round"], r["mode"], r["count"]) for r in runs) != expected:
        raise ValueError("Expected two rounds of full 1/3/7, spark 7 and worker 7")
    if len({r["session"] for r in runs}) != len(runs):
        raise ValueError("Repeated session")
    for r in runs:
        if (any(r[k] != runs[0][k] for k in ("start_tick", "ticks", "model"))
                or r["cameras"] != [f"CAM{i:02d}" for i in range(1, r["count"] + 1)]):
            raise ValueError("Different timeline, model or camera selection")
    return {n: len({r["tracking_sha256"] for r in runs if r["count"] == n}) for n in (1, 3, 7)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--refresh", action="store_true", help="Recheck even previously audited sessions")
    parser.add_argument("--matrix", action="store_true", help="Require all ten matching benchmark trials")
    args = parser.parse_args()
    runs = []
    for source in sorted(args.root.glob("*/gd3bench-*/trial.json")):
        cache = source.parent / "verified.json"
        if args.refresh or not cache.exists():
            data = report(source.parent)
            cache.write_text(json.dumps(data, indent=2), encoding="utf8")
        data = load(cache)
        print(source.parent.parent.name, data["mode"], data["count"], data["fps"], data["tail_ms"], flush=True)
        runs.append(dict(round=source.parent.parent.name, **data))
    if not runs:
        raise ValueError("No completed GD3 trials")
    if args.matrix:
        print("Distinct tracking hashes by camera count:", check_matrix(runs))
    (args.root / "report.json").write_text(json.dumps(runs, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
