"""Open-loop replay of seven synchronized cameras at 10 Hz with bounded backlog."""

import argparse
import asyncio
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter, sleep

import httpx
import numpy as np

from evaluation.prepare_api_replay import ROOT

FPS = 10
CAMERAS = 7


def timeline(directory, seconds):
    ticks = defaultdict(list)
    with (directory / "manifest.csv").open(encoding="utf8", newline="") as stream:
        for row in csv.DictReader(stream):
            tick = int(row.pop("tick"))
            path = directory / row.pop("file")
            row["frame_id"] = int(row["frame_id"])
            ticks[tick].append((row, path))
    start = min(ticks)
    groups = []
    for t in range(start, start + seconds * FPS):
        items = ticks[t]
        if (len(items) != CAMERAS or len({m["camera_id"] for m, _ in items}) != CAMERAS
                or len({m["timestamp"] for m, _ in items}) != 1):
            raise ValueError(f"Tick {t} needs seven synchronized frames")
        groups.append((t, items))
    return groups


def payload(items, size):
    meta = [m for m, _ in items]
    key = "image" if size == 1 else "images"
    files = [(key, (path.name, path.read_bytes(), "image/jpeg")) for _, path in items]
    return meta, files


async def send(client, tick, due, items, size):
    row = dict(tick=tick, frames=len(items), cameras=" ".join(m["camera_id"] for m, _ in items))
    try:
        meta, files = payload(items, size)
        route = "/detect" if size == 1 else "/detect/batch"
        data = {"metadata": json.dumps(meta[0] if size == 1 else meta)}
        sent = perf_counter()
        response = await client.post(route, data=data, files=files)
        received = perf_counter()
        response.raise_for_status()
        results = [response.json()] if size == 1 else response.json()
        if len(meta) != len(results) or any(
                result[k] != v for m, result in zip(meta, results) for k, v in m.items()):
            raise ValueError("Mismatched frame metadata")
        durations = dict(entry.strip().split(";dur=") for entry in response.headers["server-timing"].split(","))
        row.update({k: float(durations[k]) for k in ("queue", "decode", "infer", "server")})
        row.update(ahead=int(response.headers["x-requests-ahead"]),
                   http=(received - sent) * 1000, latency=(received - due) * 1000,
                   status="ok", end=received)
    except (OSError, httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        row.update(status="error", error=str(exc), end=perf_counter())
    return row


def summarize(rows, start, seconds):
    ok = [r for r in rows if r["status"] == "ok"]
    counts = Counter()
    for row in rows:
        counts[row["status"]] += row["frames"]
    elapsed = max(seconds, max(r["end"] - start for r in rows))
    within = sum(r["frames"] for r in ok if r["end"] <= start + seconds)
    result = dict(seconds=seconds, offered=sum(counts.values()), completed=counts["ok"],
                  dropped=counts["dropped"], errors=counts["error"], requests_ok=len(ok),
                  frames_in_window=within, fps_in_window=within / seconds,
                  fps_with_drain=counts["ok"] / elapsed, drain_ms=(elapsed - seconds) * 1000,
                  on_time=sum(r["frames"] for r in ok if r["latency"] <= 1000 / FPS),
                  max_ahead=max((r["ahead"] for r in ok), default=0))
    result["met_target"] = within == result["offered"] == seconds * CAMERAS * FPS
    if ok:
        # HTTP and stage statistics are per request. Tick-to-receipt latency is per frame.
        for key in ("queue", "decode", "infer", "server", "http", "latency"):
            values = [r[key] for r in ok for _ in range(r["frames"] if key == "latency" else 1)]
            result[key + "_ms"] = dict(zip(("p50", "p95"), np.percentile(values, [50, 95]).tolist()))
        result["detector_fps"] = 1000 * counts["ok"] / sum(r["infer"] for r in ok)
    return result


async def replay(client, groups, size, backlog):
    rows = []
    pending = set()

    def collect():
        for task in list(pending):
            if task.done():
                rows.extend(task.result())
                pending.remove(task)

    async def dispatch(tick, due, items):
        return await asyncio.gather(*(send(client, tick, due, items[i:i + size], size)
                                      for i in range(0, len(items), size)))

    for tick, items in groups[:5]:
        warmup = await dispatch(tick, perf_counter(), items)
        for row in warmup:
            if row["status"] != "ok":
                raise RuntimeError(row)
    start = perf_counter()
    for i, (tick, items) in enumerate(groups):
        due = start + i / FPS
        # On Windows the asyncio timer can wake early by a clock tick.
        # Recheck perf_counter so no request or drop precedes its release.
        while (remaining := due - perf_counter()) > 0:
            await asyncio.to_thread(sleep, remaining)
        collect()
        if len(pending) >= backlog or perf_counter() - due >= 1 / FPS:
            rows.append(dict(tick=tick, frames=len(items), status="dropped", end=perf_counter()))
        else:
            pending.add(asyncio.create_task(dispatch(tick, due, items)))
    if pending:
        await asyncio.gather(*pending)
    collect()
    return rows, start


async def run(args):
    groups = timeline(args.directory, args.seconds)
    args.out.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(base_url=args.url, timeout=30, trust_env=False) as client:
        health = (await client.get("/health")).raise_for_status().json()
        for size in args.batches:
            rows, start = await replay(client, groups, size, args.backlog)
            stats = summarize(rows, start, args.seconds)
            stats.update(batch_limit=size, max_pending_ticks=args.backlog, health=health,
                         start_tick=groups[0][0], stop_tick=groups[-1][0] + 1)
            for row in rows:
                row["end"] -= start
            path = args.out / f"batch-{size}"
            with path.with_suffix(".csv").open("w", encoding="utf8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=sorted(set().union(*rows)))
                writer.writeheader()
                writer.writerows(sorted(rows, key=lambda r: r["tick"]))
            path.with_suffix(".json").write_text(json.dumps(stats, indent=2), encoding="utf8")
            print(json.dumps(stats), flush=True)
            if stats["errors"]:
                raise RuntimeError(f"See {path}.csv")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--directory", type=Path, default=ROOT / "jpeg")
    parser.add_argument("--out", type=Path, default=ROOT / "benchmark")
    parser.add_argument("--batches", type=int, nargs="+", choices=range(1, 8), default=[1, 4, 7])
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--backlog", type=int, default=2)
    args = parser.parse_args()
    if args.seconds < 1 or args.backlog < 1:
        parser.error("seconds and backlog must be positive")
    asyncio.run(run(args))
