"""Audit GD6.2 browser timings against Kafka, worker, Spark, PostgreSQL and Parquet."""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path

from evaluation.report_gd3 import load, distribution, report, output_timings


def timings(path, info, cameras, receipts):
    sent = {(t, c): ms for t, c, _, _, ms, _ in receipts}
    first = min(sent.values())
    frame_times = {}
    with (path / "worker/frames.jsonl").open(encoding="utf8") as stream:
        for f in map(json.loads, stream):
            if f["frame_id"] is not None:
                frame_times[f["camera_id"], f["frame_id"]] = sent[f["tick"], f["camera_id"]]
    saved_hits, saved_metrics = output_timings(path, info, sent, frame_times)
    saved = {}
    for (camera, stamp), ms in saved_metrics.items():
        end = round(datetime.fromisoformat(stamp).timestamp()*10)
        saved[camera, end] = sent[end-1, camera]+ms
    windows, crossings, types = [], [], Counter()
    start, stop = info["start"], info["start"] + info["ticks"]
    for t in range(start, stop-119, 100):
        end = t+100
        block = load(path / "worker/live" / f"{t}.json")
        paint = load(path / f"paint-{end}.json")
        if (block["session"] != info["session"] or paint["session"] != info["session"]
                or paint["end"] != end or set(block["rows"]) != set(cameras)):
            raise ValueError("Wrong session or window")
        last_input = max(sent[end-1, c] for c in cameras)
        gates = [block["ready_ms"], *(saved[c, end] for c in cameras)]
        for c, line, tid, frame, direction in block["hits"]:
            source = frame_times[c, frame]
            gates.append(source+saved_hits[c, frame, line, tid])
            crossings.append(paint["painted"]-source)
        if not last_input <= max(gates) <= paint["painted"] <= paint["received"]:
            raise ValueError(f"Inspect clocks, commit and browser at {end}")
        if windows and paint["painted"] <= windows[-1]["paint_ms"]+first:
            raise ValueError("Repeated or unordered paint")
        for c, r in block["rows"].items():
            if r["last"] != end-1 or r["source_ticks"] != 100 or r["valid_ticks"] != 100:
                raise ValueError("Incomplete reference interval")
            if not (path / "worker/live" / f"{c}-{end-1}.jpg").is_file():
                raise ValueError("Missing preview")
        types.update(e["kind"] for e in block["events"])
        windows.append(dict(end=end, paint_ms=paint["painted"]-first, e2e_ms=paint["painted"]-last_input,
                            after_ready_ms=paint["painted"]-max(gates),
                            after_worker_ms=paint["painted"]-block["ready_ms"],
                            alerts=len(block["events"]), scores=sum(r["score"] is not None
                                                                   for r in block["rows"].values())))
    if not windows:
        raise ValueError("No finalized live windows")
    return dict(windows=windows, displayed_frames=len(windows)*100*len(cameras),
                display_fps=round(len(windows)*100*len(cameras)*1000/windows[-1]["paint_ms"], 2),
                e2e_ms=distribution([w["e2e_ms"] for w in windows]),
                after_ready_ms=distribution([w["after_ready_ms"] for w in windows]),
                crossing_display_ms=distribution(crossings), displayed_hits=len(crossings),
                alerts=dict(types), scores=sum(w["scores"] for w in windows))


def audit(path):
    info = load(path / "trial.json")
    if not info.get("dashboard") or info["mode"] != "full":
        raise ValueError("Missing live dashboard")
    result = report(path)
    trace = load(path / "worker/timing.json")
    result["live"] = timings(path, info, result["cameras"], trace["receipts"])
    return result


def matrix(runs):
    if (sorted(r["count"] for r in runs) != [1, 3, 7] or len({r["session"] for r in runs}) != 3
            or any((r["start_tick"], r["ticks"], r["model"]) !=
                   (runs[0]["start_tick"], runs[0]["ticks"], runs[0]["model"])
                   or r["cameras"] != [f"CAM{i:02d}" for i in range(1, r["count"]+1)] for r in runs)):
        raise ValueError("Expected one matched 1/3/7 matrix")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--partial", action="store_true", help="Inspect completed sessions during a run")
    args = parser.parse_args()
    runs = []
    for trial in sorted(args.root.glob("gd3bench-full-*/trial.json")):
        item = audit(trial.parent)
        runs.append(item)
        print(item["session"], item["live"]["display_fps"], item["live"]["e2e_ms"], flush=True)
    if not args.partial:
        matrix(runs)
        (args.root / "report.json").write_text(json.dumps(runs, indent=2)+"\n", encoding="utf8")
