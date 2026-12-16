"""Validate the outage, Spark retry and the live view on the same seven-camera run."""
import argparse
from collections import Counter
import json
from pathlib import Path

from dashboard.live import cameras, committed, snapshot
from evaluation.check_camera_events import check as worker_check
from evaluation.check_storage import check as storage_check
from evaluation.gd63_source import GAP, START, STOP
from spatial.plaza import CAMERAS


def require(ok, message):
    if not ok:
        raise ValueError(message)


def compare(expected, actual):
    missing = Counter(expected) - Counter(actual)
    extra = Counter(actual) - Counter(expected)
    return dict(missing=sum(missing.values()), extra=sum(extra.values()),
                duplicates=len(actual)-len(set(actual)))


def check_view(data):
    require(data["done"] and data["end"] == 1500 and len(data["cameras"]) == 7, "Incomplete view")
    for cam in data["cameras"]:
        first, gap, last = cam["rows"]
        require([r["start_tick"] for r in cam["rows"]] == [1200, 1300, 1400], "Out-of-order snapshots")
        require(all(r["status"] == "OK" and r["source_ticks"] == 100 and r["occupancy"] is not None
                    and r["camera_avg"] is not None for r in (first, last)), "Recovery incomplete")
        require(gap["status"] == "NO_DATA" and gap["valid_ticks"] == 0 and
                all(gap[k] is None for k in ("occupancy", "density_m2", "mean_1m", "score")),
                "Gap must disable fusion")
        if cam["name"] == GAP[0]:
            require(gap["source_ticks"] == 0 and all(gap[k] is None for k in
                    ("IN", "OUT", "flow", "FORWARD", "REVERSE", "frame", "camera_avg")),
                    "Missing camera was presented as an observation")
        else:
            require(gap["source_ticks"] == 100 and gap["flow"] is not None
                    and gap["camera_avg"] is not None, "Healthy camera was lost")
    return {c["name"]: [r["occupancy"] for r in c["rows"]] for c in data["cameras"]}


def check(out):
    def read(name):
        return json.loads((out / name).read_bytes())

    summary = read("worker/summary.json")
    verified = read("delivery.verified.json")
    restart = read("restart.json")
    session = verified["session_id"]
    require(verified["test_gap"] == GAP and verified["start_tick"] == START and verified["stop_tick"] == STOP
            and tuple(verified["cameras"]) == CAMERAS and restart["session"] == session
            and summary["session"]["session_id"] == session, "Wrong trial")
    require(restart["ledger_before"] == restart["ledger_after"] and not restart["subsequent_input_rows"],
            "Non-idempotent restart")
    expected = [(t, c) for t in range(START, STOP) for c in CAMERAS]
    actual = [(t, c) for t, c, *_ in read("worker/timing.json")["receipts"]]
    stats = compare(expected, actual)
    require(not any(stats.values()) and not summary["duplicates"], "Input mismatch")
    gap = [(i, GAP[0]) for i in range(GAP[1], GAP[2])]
    require([(v["tick"], v["camera_id"]) for v in verified["missing_events"]] == gap,
            "Unexpected missing input")
    audit = worker_check(out / "worker")
    require([(g["tick"], g["camera"]) for g in audit["frames"]["gaps"]] == gap, "Worker gap mismatch")
    db = storage_check(out / "spark", summary)
    expected_counts = {k.replace("-", "_"): v for k, v in audit["verified"].items()}
    require(db["source_rows"] == expected_counts and db["sql_windows"] == 7 and db["parquet_files"] == 1
            and len(list((out / "spark/parquet").glob("*.parquet"))) == 1, "Storage mismatch")
    meta = dict(session=session, start=START, ticks=STOP-START, count=7, phase="done")
    view = snapshot(meta, out, cameras(), *committed(meta))
    counts = check_view(view)
    return dict(session=session, model=summary["model"], start_tick=START, stop_tick=STOP,
                gap=GAP, records=len(actual), available=verified["available"], intentional_missing=len(gap),
                input_check=stats, batches=summary["batches"], events=audit["verified"],
                sql_records=db["source_rows"], sql_windows=db["sql_windows"], parquet_files=db["parquet_files"],
                # Both audits above reject any mismatched event, including multiplicity.
                missing_after_restart=sum((Counter(expected_counts)-Counter(db["source_rows"])).values()),
                extra_after_restart=sum((Counter(db["source_rows"])-Counter(expected_counts)).values()),
                cameras=db["cameras"], occupancy=counts, restart=restart)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out
    report = check(out)
    (out / "report.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")
    print(report["session"], report["events"], "verified")
