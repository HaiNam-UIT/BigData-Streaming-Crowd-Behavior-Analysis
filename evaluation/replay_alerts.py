"""Replay GD5.3 on the full V7 clock and prepare independent video review windows."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ai_service.config import load_yaml
from ai_service.preprocessing import ReplayTimeline
from evaluation.check_gd51 import require
from spatial.plaza import CAMERAS, ROOT
from streaming.contracts import encode_event
from streaming.rules import RuleState, Window, cluster_ticks
from training.confirm_crossings import OUTPUT, SERIES, RUNS

TYPES = ("DENSITY_SPIKE", "POSSIBLE_GATHERING", "POSSIBLE_COUNTERFLOW")
RULES = ROOT / "configs/alert_rules.yaml"
OUT = RUNS / "gd53"
UPDATED = RUNS / "gd53_fixed"


def load_data(series, confirmations, cfg, zones):
    report = json.loads((ROOT / "docs/gd5-1.json").read_bytes())
    require((cfg["site_id"], cfg["session_id"]) == (report["site_id"], report["session_id"]), "Wrong session")
    for name, path in (("ticks.parquet", series / "ticks.parquet"),
                       ("crossings.parquet", series / "crossings.parquet"),
                       ("confirmations.csv", confirmations)):
        require(sha256(path.read_bytes()).hexdigest() == report["files"][name], f"Input mismatch: {path}")
    ticks = pd.read_parquet(series / "ticks.parquet")
    require(np.array_equal(ticks.tick, np.arange(cfg["timeline"]["ticks"])), "Invalid clock")
    points = pd.read_parquet(series / "points.parquet")
    require(np.isfinite(points[["x_m", "y_m"]]).all().all() and points.zone_id.isin(zones).all()
            and points.tick.isin(ticks.tick[ticks.complete]).all(), "Invalid projections")
    counts = points.groupby(["tick", "zone_id"]).size().unstack(fill_value=0)
    np.testing.assert_array_equal(counts.reindex(index=ticks.tick, columns=zones, fill_value=0),
                                  ticks[zones].fillna(0))
    events = pd.read_csv(confirmations)
    require((events.confirmed_tick >= events.tick).all(), "Early confirmation")
    return ticks, points, events


def coverage(ticks, clocks):
    valid = np.array([all(clock.source_frame(t) is not None for clock in clocks.values()) for t in ticks.tick])
    np.testing.assert_array_equal(valid, ticks.complete)
    return {i: bool(i+100 <= len(valid) and valid[i:i+100].all()) for i in range(0, len(valid), 100)}


def local_counts(events, valid):
    # Replay continuously across GD5.1 split boundaries, but never cross a missing bin.
    segment, run = {}, 0
    for start, ok in valid.items():
        if not ok:
            run += 1
        else:
            segment[start] = run
    result = Counter()
    for e in events.itertuples():
        if e.direction not in ("FORWARD", "REVERSE"):
            continue
        original, known = e.tick//100*100, e.confirmed_tick//100*100
        if original in segment and segment.get(known) == segment[original]:
            result[e.camera_id, known, e.direction] += 1
    return result


def review_rows(cam, zone, path, clock, valid, context):
    """Blind, exhaustive tasks. Labels refer to the scoring interval, not the lead-in."""
    run_start = None
    for start, ok in valid.items():
        if not ok:
            run_start = None
            continue
        if run_start is None:
            run_start = start
        if (start - run_start) % 300:
            continue
        stop = start
        while stop < start + 300 and valid.get(stop):
            stop += 100
        lead = max(run_start, start - context)
        yield dict(sample_id=f"{cam}_{start:05d}", camera_id=cam, zone_id=zone, video=path,
                   context_frame=clock.source_frame(lead), start_frame=clock.source_frame(start),
                   stop_frame=clock.source_frame(stop-1)+1, start_tick=start, stop_tick=stop,
                   density_spike="", gathering="", counterflow="", reviewer="", notes="")


def event_counts(yellow, clocks, lateness):
    """Finalize [start, end) at end + lateness. The tick at the deadline is not available yet."""
    counts, audit = Counter(), []
    for e in yellow.sort_values("confirmed_tick").itertuples():
        clock = clocks[e.camera_id]
        start = e.tick//100*100
        deadline = start+100+lateness
        if not (0 <= e.tick <= e.confirmed_tick < clock.ticks):
            raise ValueError("Invalid event clock")
        if clock.source_frame(e.tick) is None or clock.source_frame(e.confirmed_tick) is None:
            raise ValueError("Missing local frame for crossing")
        if deadline > clock.ticks:
            status = "unfinished"
        elif e.confirmed_tick >= deadline:
            status = "late"
        else:
            status = "accepted"
            counts[e.camera_id, start, e.direction] += 1
        audit.append(dict(camera_id=e.camera_id, track_id=e.track_id, direction=e.direction,
                          tick=e.tick, confirmed_tick=e.confirmed_tick, deadline=deadline, status=status))
    return counts, pd.DataFrame(audit)


def replay(series, confirmations, rules, out, baseline=False):
    cfg = load_yaml(ROOT / "producer/video_sources.yaml")
    config = load_yaml(rules)
    if baseline:
        config.pop("replay", None)
    policy = config.get("replay")
    geometry = load_yaml(ROOT / "configs/geometry.yaml")
    areas = json.loads((ROOT / "docs/gd4-4.json").read_bytes())["exclusive_area_m2"]
    cameras = {c["camera_id"]: c for c in cfg["cameras"]}
    lines = {l["camera_id"]: l["line_id"] for l in geometry["lines"] if l["line_type"] == "flow"}
    require(set(cameras) == set(lines) == set(CAMERAS), "Missing camera or local line")
    zones = [cameras[cam]["zone_id"] for cam in CAMERAS]
    clocks = {cam: ReplayTimeline.from_config(cfg["timeline"], cam) for cam in CAMERAS}
    ticks, points, events = load_data(series, confirmations, cfg, zones)
    yellow = events[events.direction.isin(["FORWARD", "REVERSE"])]
    require(yellow.camera_id.map(lines).eq(yellow.line_id).all(), "Incorrect flow line")
    valid = coverage(ticks, clocks)
    if policy:
        counts, audit = event_counts(yellow, clocks, policy["allowed_lateness_ticks"])
    else:
        counts = local_counts(events, valid)
    observed = ticks.groupby(ticks.tick//100).complete.sum()
    groups = points.groupby(["zone_id", points.tick//100]).indices
    xy = points[["x_m", "y_m"]].to_numpy()
    times = points.tick.to_numpy()
    rows, alerts, tasks = [], [], []
    for cam, zone in zip(CAMERAS, zones):
        clock = clocks[cam]
        state = RuleState(config, clock, cfg["site_id"], cfg["session_id"], cam, zone, lines[cam], areas[zone])
        context = max(config["history_bins"], config["gathering"]["consecutive_bins"]-1)*100
        local_ok = {i: sum(clock.source_frame(t) is not None for t in range(i, i+100)) for i in valid}
        review_valid = {i: n == 100 for i, n in local_ok.items()} if policy else valid
        tasks.extend(review_rows(cam, zone, cameras[cam]["file"], clock, review_valid, context))
        for start, ok in valid.items():
            row = dict(camera_id=cam, zone_id=zone, start_tick=start, complete=ok)
            window = None
            n = int(observed.loc[start//100])
            line_ticks = local_ok[start]
            if policy:
                if start+100+policy["allowed_lateness_ticks"] > clock.ticks:
                    line_ticks = 0
                row.update(valid_ticks=n, line_ticks=line_ticks)
            if ok or (policy and start+100 <= clock.ticks):
                idx = groups.get((zone, start//100), np.array([], dtype=int))
                clusters = cluster_ticks(times[idx], xy[idx], config["gathering"])
                window = Window(start, len(idx)/n if n else 0, counts[cam, start, "FORWARD"],
                                counts[cam, start, "REVERSE"], clusters, n, line_ticks)
                row.update(occupancy=window.occupancy, forward=window.forward, reverse=window.reverse,
                           cluster_centers=len(clusters))
                if policy and n < 100-policy["max_missing_ticks"]:
                    row["occupancy"] = None
                if policy and line_ticks < 100-policy["max_missing_ticks"]:
                    row.update(forward=None, reverse=None)
            emitted = state.update(start, window)
            if policy:
                row["groups"] = "|".join(sorted(k for k, (_, s) in state.groups.items() if s == start))
            row["active"] = "|".join(sorted(state.active))
            row["emitted"] = "|".join(a["alert_type"] for a in emitted)
            rows.append(row)
            alerts.extend(emitted)
    alerts.sort(key=lambda a: (a["timestamp"], a["zone_id"], a["alert_type"]))
    require(len({a["alert_id"] for a in alerts}) == len(alerts), "Duplicate alert")
    encoded = [encode_event("congestion-alerts", a)[1].decode("utf8") for a in alerts]
    report = dict(site=cfg["site_id"], session=cfg["session_id"], ticks=len(ticks),
                  alerts=len(alerts), yellow_events=len(yellow),
                  complete_ticks=int(ticks.complete.sum()), points=len(points), windows=len(valid),
                  complete_windows=sum(valid.values()), excluded=[i for i in valid if not valid[i]],
                  yellow_confirmed=sum(counts.values()), review_tasks=len(tasks), config=config,
                  points_sha256=sha256((series/"points.parquet").read_bytes()).hexdigest(),
                  cameras={}, totals={kind: 0 for kind in TYPES})
    for cam in CAMERAS:
        hits = Counter(a["alert_type"] for a in alerts if a["evidence"]["camera_id"] == cam)
        report["cameras"][cam] = {kind: hits[kind] for kind in TYPES}
        for kind in TYPES:
            report["totals"][kind] += hits[kind]
    out.mkdir(parents=True, exist_ok=True)
    if policy:
        report["confirmation_status"] = audit.status.value_counts().to_dict()
        report["partial_windows"] = [r["camera_id"] + "/" + str(r["start_tick"]) for r in rows
                                     if not r["complete"] and r.get("occupancy") is not None]
        report["excluded"] = [start for start in valid if start+100 > len(ticks)
                              or observed.loc[start//100] < 100-policy["max_missing_ticks"]]
        report["eligible_zone_windows"] = len(valid)-len(report["excluded"])
        audit.to_csv(out / "event_time.csv", index=False)
    (out / "alerts.jsonl").write_text("".join(line+"\n" for line in encoded), encoding="utf8")
    columns = ["alert_id", "camera_id", "zone_id", "alert_type", "context_start_tick",
               "emitted_tick", "emitted_seconds", "metric", "value", "threshold"]
    if policy:
        columns.extend(["window_end_tick", "group_id", "center_m"])
    table = [dict(a["evidence"], alert_id=a["alert_id"], zone_id=a["zone_id"],
                  alert_type=a["alert_type"], emitted_seconds=a["evidence"]["emitted_tick"]/10)
             for a in alerts]
    pd.DataFrame(table, columns=columns).to_csv(out / "alerts.csv", index=False)
    pd.DataFrame(rows).to_csv(out / "windows.csv", index=False)
    pd.DataFrame(tasks).to_csv(out / "review_template.csv", index=False)
    pd.DataFrame(columns=["sample_id", "camera_id", "event_type", "start_tick", "stop_tick",
                          "reviewer", "notes"]).to_csv(out / "events_template.csv", index=False)
    (out / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")
    print("Windows", len(rows), "review tasks", len(tasks), "alerts", len(alerts), report["totals"])
    for cam, result in report["cameras"].items():
        print(cam, *result.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series", type=Path, default=SERIES)
    parser.add_argument("--confirmations", type=Path, default=OUTPUT / "confirmations.csv")
    parser.add_argument("--rules", type=Path, default=RULES)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--baseline", action="store_true", help="Reproduce original GD5.3 confirmation-time rules")
    args = parser.parse_args()
    if args.out is None:
        args.out = OUT if args.baseline else UPDATED
    replay(**vars(args))
