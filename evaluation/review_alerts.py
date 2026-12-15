"""Cross-check GD5.3 with a different detector, event time and shifted windows."""
import json
from argparse import ArgumentParser
from pathlib import Path

import numpy as np
import pandas as pd

from ai_service.config import load_yaml
from ai_service.preprocessing import ReplayTimeline
from evaluation.replay_alerts import RULES, OUT, coverage, local_counts
from evaluation.plaza_crossings import crossings, session_tracks
from spatial.plaza import ROOT, CAMERAS
from streaming.rules import RuleState, Window, cluster_ticks
from training.confirm_crossings import OUTPUT, RUNS, SERIES

REVIEW = RUNS / "gd53_review"
ALT = RUNS / "cam07_review/yolo11n/series"


def alternate(cfg, clocks, geo, out):
    meta = json.loads((RUNS / "gd42/report.json").read_bytes())
    stream = session_tracks(RUNS / "full_35m_7cam", clocks, geo, meta)
    events = crossings(stream, geo, clocks, cfg["session_id"], include_confirmation=True)
    original = pd.read_parquet(ALT / "crossings.parquet").reset_index(drop=True)
    pd.testing.assert_frame_equal(events.drop(columns="confirmed_tick").reset_index(drop=True),
                                  original, check_dtype=False)
    events.to_csv(out / "y11.csv", index=False)


def evaluate(series, events, cfg, clocks, geo, offset=0, event_time=False):
    areas = json.loads((ROOT / "docs/gd4-4.json").read_bytes())["exclusive_area_m2"]
    rules = load_yaml(RULES)
    rules.pop("replay", None)  # Reproduce the original 56-alert audit.
    ticks = pd.read_parquet(series / "ticks.parquet")
    valid = coverage(ticks, clocks)
    pts = pd.read_parquet(series / "points.parquet")
    groups = pts.groupby(["zone_id", (pts.tick-offset)//100]).indices
    xy = pts[["x_m", "y_m"]].to_numpy()
    times = pts.tick.to_numpy()
    if event_time:
        events = events.assign(confirmed_tick=events.tick)
    counts = local_counts(events, valid)
    flow = {l["camera_id"]: l["line_id"] for l in geo["lines"] if l["line_type"] == "flow"}
    rows = []
    for source in cfg["cameras"]:
        cam, zone = source["camera_id"], source["zone_id"]
        state = RuleState(rules, clocks[cam], cfg["site_id"], cfg["session_id"], cam, zone, flow[cam], areas[zone])
        local = events[(events.camera_id == cam) & (events.tick >= offset)]
        shifted = local.groupby([(local.tick-offset)//100, "direction"]).size()
        for i in valid:
            start = i+offset
            if start+100 > len(ticks) or not ticks.complete.iloc[start:start+100].all():
                state.update(i, None)
                continue
            idx = groups.get((zone, i//100), np.array([], dtype=int))
            clusters = cluster_ticks(times[idx], xy[idx], rules["gathering"])
            f, r = [int(shifted.get((i//100, d), 0) if offset else counts[cam, i, d])
                    for d in ("FORWARD", "REVERSE")]
            win = Window(i, len(idx)/100, f, r, clusters)
            emitted = state.update(i, win)
            rows.append(dict(camera=cam, end=start+100, people=len(idx)/100, forward=f, reverse=r,
                             active="|".join(sorted(state.active)), emitted="|".join(a["alert_type"] for a in emitted)))
    return pd.DataFrame(rows)


def interruptions(folder, events, cfg, model):
    """Retrospective sensitivity only. Average observed ticks, never fill missing people with zero."""
    ticks = pd.read_parquet(folder / "ticks.parquet")
    areas = json.loads((ROOT / "docs/gd4-4.json").read_bytes())["exclusive_area_m2"]
    rules = load_yaml(RULES)
    gap_rows = []
    # First and last partial segments, including warm-up after the joint outage.
    missing = np.flatnonzero(~ticks.complete.to_numpy(dtype=bool))
    if missing.tolist() != [8378] or len(ticks) != 20983 or rules["history_bins"] != 6:
        raise ValueError("Expected original Plaza clock and one-minute reference")
    for c in cfg["cameras"]:
        cam, zone = c["camera_id"], c["zone_id"]
        local = events[(events.camera_id == cam) & events.direction.isin(["FORWARD", "REVERSE"])]
        for t in [*range(8400, 9100, 100), len(ticks)]:
            if cam == "CAM07" and t != len(ticks):
                continue
            b = float(ticks[zone].iloc[t-700:t-100].mean())
            v = float(ticks[zone].iloc[t-100:t].mean())
            d = rules["density_spike"]
            if v-b >= max(areas[zone]*d["min_gain_per_m2"], d["min_gain_people"], (d["min_ratio"]-1)*b):
                gap_rows.append((cam, "DENSITY_SPIKE", t, model, round(b, 4), round(v, 4)))
            sub = local[local.tick.between(t-700, t-1)]
            past = sub[sub.tick < t-100].direction.value_counts()
            now = sub[sub.tick >= t-100].direction.value_counts()
            flow = rules["counterflow"]
            if past.sum() < flow["min_history_crossings"] or past.max() < flow["dominant_share"]*past.sum():
                continue
            same = now.get(past.idxmax(), 0)
            opposite = now.sum() - same
            if opposite >= flow["min_opposite"] and opposite > same:
                gap_rows.append((cam, "POSSIBLE_COUNTERFLOW", t, model,
                                 f"{past.get('FORWARD', 0)}/{past.get('REVERSE', 0)}",
                                 f"{now.get('FORWARD', 0)}/{now.get('REVERSE', 0)}"))
    return gap_rows


def disks(folder):
    """Inspect simultaneous groups even when the whole zone already has an active alert."""
    points = pd.read_parquet(folder / "points.parquet")
    cfg = load_yaml(RULES)["gathering"]
    previous = set()
    hits = []
    for i in range(209):
        if i == 83:
            previous = set()
            continue
        g = points[points.tick.between(i*100, i*100+99)]
        current = set(cluster_ticks(g.tick.to_numpy(), g[["x_m", "y_m"]].to_numpy(), cfg))
        hits.extend((i, *center) for center in sorted(current & previous))
        previous = current
    return pd.DataFrame(hits, columns=["i", "x", "y"])


def run(out, reuse):
    out.mkdir(exist_ok=True, parents=True)
    cfg = load_yaml(ROOT / "producer/video_sources.yaml")
    geo = load_yaml(ROOT / "configs/geometry.yaml")
    clocks = {cam: ReplayTimeline.from_config(cfg["timeline"], cam) for cam in CAMERAS}
    if not reuse:
        alternate(cfg, clocks, geo, out)
    reference = pd.read_csv(OUT / "alerts.csv")
    reference.insert(0, "number", range(1, len(reference)+1))
    v7 = pd.read_csv(OUTPUT / "confirmations.csv")
    y11 = pd.read_csv(out / "y11.csv")
    gap_rows = []
    for name, folder, events in (("v7", SERIES, v7), ("yolo11n", ALT, y11)):
        original_events = pd.read_parquet(folder / "crossings.parquet").reset_index(drop=True)
        pd.testing.assert_frame_equal(events.drop(columns="confirmed_tick"), original_events, check_dtype=False)
        gap_rows.extend(interruptions(folder, events, cfg, name))
        disks(folder).to_csv(out / f"{name}_global.csv", index=False)
    pd.DataFrame(gap_rows, columns=["camera", "kind", "end", "model", "past", "current"]).to_csv(
        out / "interruptions.csv", index=False)
    original = pd.read_csv(OUT / "windows.csv", keep_default_na=False)
    original = original[original.complete].assign(end=lambda d: d.start_tick+100).rename(columns={"camera_id":"camera"})
    scans = {}
    for name, folder, events, offset, retrospect in (
            ("y11", ALT, y11, 0, False), ("v7_time", SERIES, v7, 0, True),
            ("y11_time", ALT, y11, 0, True), ("v7_shift", SERIES, v7, 50, True),
            ("y11_shift", ALT, y11, 50, True)):
        data = evaluate(folder, events, cfg, clocks, geo, offset, retrospect)
        data.to_csv(out / f"{name}_windows.csv", index=False)
        scans[name] = data
        print(name, len(data), int(data.emitted.ne("").sum()), flush=True)

    def active(df, cam, kind, t, radius=0):
        return ((df.camera == cam) & df.active.str.contains(kind) & ((df.end-t).abs() <= radius)).any()
    for name, table in scans.items():
        reference[name] = [active(table, a.camera_id, a.alert_type, a.emitted_tick,
                                  50 if name.endswith("shift") else 0) for a in reference.itertuples()]
    reference.to_csv(out / "compare.csv", index=False)
    extra = {}
    for name, table in scans.items():
        for row in table[table.emitted.ne("")].itertuples():
            for kind in row.emitted.split("|"):
                if active(original, row.camera, kind, row.end, 100):
                    continue
                extra.setdefault((row.camera, kind, row.end), []).append(name)
    missing = pd.DataFrame([dict(camera=cam, kind=k, end=t, sources="|".join(names))
                            for (cam, k, t), names in sorted(extra.items())])
    missing.to_csv(out / "extra.csv", index=False)
    print(len(missing), "unmatched onsets")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=REVIEW)
    parser.add_argument("--reuse", action="store_true")
    run(**vars(parser.parse_args()))
