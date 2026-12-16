"""GD5.1. Prepare separate zone and local crossing histories from CAM07-reviewed V7."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ai_service.config import load_yaml
from ai_service.preprocessing import ReplayTimeline
from spatial.plaza import CAMERAS, ROOT
from spatial.timeseries import layout, windows
from training.confirm_crossings import OUTPUT, SERIES
from training.temporal import (FEATURES, MINUTE, STEP, GROUPS, line_features, partitions,
                               sequences, zone_features)


def load_inputs(series, confirmations):
    cfg = load_yaml(ROOT / "producer/video_sources.yaml")
    timeline = cfg["timeline"]
    geo = load_yaml(ROOT / "configs/geometry.yaml")
    mapping = layout(geo, load_yaml(ROOT / "configs/verified_routes.yaml"))
    report = json.loads((ROOT / "docs/cam07-review.json").read_bytes())
    ref = report["v7"]["after"]["session"]
    spatial = json.loads((ROOT / "docs/gd4-4.json").read_bytes())
    session = json.loads((ROOT / "docs/gd4-4-v7.json").read_bytes())["session"]
    if (timeline["fps"] != 10 or mapping[2] or report["line_counting"] != geo["line_counting"]
            or geo["session_id"] != cfg["session_id"] or geo["site_id"] != cfg["site_id"]):
        raise ValueError("Expected GD4.4 Plaza settings with local lines only")
    clocks = {c: ReplayTimeline.from_config(timeline, c) for c in CAMERAS}
    ticks = pd.read_parquet(series / "ticks.parquet")
    events = pd.read_csv(confirmations)
    if (not np.array_equal(ticks.tick, np.arange(timeline["ticks"]))
            or ticks.total.sum() != session["total"] or ticks.complete.sum() != session["complete_ticks"]
            or not ticks.loc[ticks.complete, list(mapping[0].values())].sum(axis=1).eq(
                ticks.loc[ticks.complete, "total"]).all()):
        raise ValueError("Unexpected V7 coverage or occupancy totals")
    missing = [(t, c) for c in CAMERAS for t in ticks.tick if clocks[c].source_frame(t) is None]
    if list(ticks.loc[~ticks.complete, ["tick", "missing_cameras"]].itertuples(index=False, name=None)) != missing:
        raise ValueError("Incorrect camera gap")
    if (events.groupby("camera_id").size().to_dict() != ref["cameras"]
            or events[events.camera_id == "CAM07"].groupby("direction").size().to_dict() != ref["cam07"]
            or not events.confirmed_tick.between(0, len(ticks)-1).all()
            or not pd.api.types.is_integer_dtype(events.confirmed_tick)):
        raise ValueError("Expected reviewed V7 crossings")
    keys = ["camera_id", "tick", "line_id", "track_id", "direction", "frame_id"]
    original = pd.read_parquet(series / "crossings.parquet")
    pd.testing.assert_frame_equal(events[keys].sort_values(keys).reset_index(drop=True),
                                  original[keys].sort_values(keys).reset_index(drop=True), check_dtype=False)
    rebuilt = windows(ticks, events, clocks, *mapping)
    tables = []
    for name, expected in zip(("zones", "lines", "routes"), rebuilt):
        table = pd.read_csv(series / f"{name}_10s.csv")
        if len(table) != len(expected):
            raise ValueError(f"Missing or duplicate {name} windows")
        if len(expected):
            cols = ["start_tick", "owner_camera"] if name == "zones" else [
                "start_tick", "camera_id", "line_id", "direction"]
            def canonical(df):
                values = df.sort_values(cols).reset_index(drop=True).convert_dtypes()
                return values.astype(object).where(values.notna(), None)

            pd.testing.assert_frame_equal(canonical(table), canonical(expected),
                                          check_dtype=False, check_exact=False, atol=1e-8, rtol=0)
        tables.append(table)
    zones = zone_features(tables[0], spatial["exclusive_area_m2"])
    lines, delays = line_features(zones, tables[1], events)
    for frame in (zones, lines):
        frame.insert(0, "site_id", cfg["site_id"])
        frame.insert(1, "session_id", cfg["session_id"])
    return zones, lines, delays


def counts(index):
    return {split: int((index.split == split).sum()) for split in GROUPS}


def prepare(frame, kind, out):
    frame.drop(columns="run").to_csv(out / f"{kind}_10s.csv", index=False)
    columns = FEATURES[kind]
    train = frame.loc[frame.complete & frame.split.eq("train"), columns]
    mean = train.mean().to_numpy()
    scale = train.std(ddof=0).replace(0, 1).to_numpy()
    if not np.isfinite([mean, scale]).all():
        raise ValueError("Invalid train statistics")
    report = dict(features=columns, train_mean=mean.tolist(), train_scale=scale.tolist(),
                  train_rows=len(train), sample_counts={}, per_camera={})
    for minutes in (1, 3, 5):
        index, x, future = sequences(frame, kind, horizon=minutes*MINUTE)
        if kind == "zones":
            index["zone_id"] = index.camera_id.map(frame.groupby("camera_id").zone_id.first())
        else:
            index["line_id"] = index.camera_id.map(frame.groupby("camera_id").flow_id.first())
        report["sample_counts"][str(minutes)] = counts(index)
        if minutes == 1:
            for cam in CAMERAS:
                group = index[index.camera_id == cam]
                report["per_camera"][cam] = counts(group)
                if min(counts(group).values()) == 0:
                    raise ValueError(f"No complete 1m sample for {cam}")
            report["origins"] = counts(index.drop_duplicates(["split", "target_start_tick"]))
        for split in GROUPS:
            take = index.split.eq(split).to_numpy()
            path = out / f"{kind}_{minutes}m_{split}"
            subset = index.loc[take].reset_index(drop=True)
            subset.to_csv(path.with_suffix(".csv"), index=False)
            target = "mean_occupancy" if kind == "zones" else "flow_crossings"
            np.savez_compressed(path.with_suffix(".npz"), X=x[take], X_scaled=(x[take]-mean)/scale,
                                y=subset[target].to_numpy(dtype=float), target=target,
                                future=future[take], features=np.asarray(columns),
                                camera_id=subset.camera_id.to_numpy(dtype=str),
                                target_start_tick=subset.target_start_tick.to_numpy(dtype=int))
    return report


def run(series, out):
    confirmations = out / "confirmations.csv"
    zones, lines, delays = load_inputs(series, confirmations)
    geometry = load_yaml(ROOT / "configs/geometry.yaml")
    for kind in ("boundary", "flow"):
        selected = [r for r in geometry["lines"] if r["line_type"] == kind]
        ids = {r["camera_id"]: r["line_id"] for r in selected}
        if len(selected) != len(CAMERAS) or set(ids) != set(CAMERAS):
            raise ValueError("Expected one local line of each type per camera")
        lines[kind + "_id"] = lines.camera_id.map(ids)
    n = zones.start_tick.nunique()
    axis = zones.drop_duplicates("start_tick")
    axis = axis.sort_values("start_tick").copy()
    axis["run"] = (axis.split.ne(axis.split.shift()) | ~axis.complete).cumsum()
    lengths = axis[axis.complete].groupby(["split", "run"], sort=False).size()
    report = dict(site_id=zones.site_id.iloc[0], session_id=zones.session_id.iloc[0],
                  bin_seconds=10, history_seconds=60, bins=n, complete_bins=int(axis.complete.sum()),
                  gaps=axis.loc[~axis.complete, ["start_tick", "valid_ticks"]].to_dict("records"),
                  ranges={k: [a*STEP, b*STEP] for k, (a, b) in partitions(n).items()},
                  confirmation=delays, files={}, history_check={},
                  continuous_bins={k: lengths.loc[k].tolist() for k in GROUPS})
    for path in [series / name for name in ("zones_10s.csv", "lines_10s.csv", "routes_10s.csv",
                                            "ticks.parquet", "crossings.parquet")] + [confirmations]:
        report["files"][path.name] = sha256(path.read_bytes()).hexdigest()
    for kind, frame in (("zones", zones), ("lines", lines)):
        report[kind] = prepare(frame, kind, out)
        print(kind, report[kind]["sample_counts"], flush=True)
    for past in (1, 3, 5):
        for horizon in (1, 3, 5):
            index, _, _ = sequences(zones, "zones", history=past*MINUTE, horizon=horizon*MINUTE)
            report["history_check"][f"{past}m_to_{horizon}m"] = counts(index.drop_duplicates("target_start_tick"))
    report["distribution"] = []
    for (cam, split), group in zones[zones.complete].groupby(["camera_id", "split"], sort=False):
        report["distribution"].append(dict(camera=cam, zone=group.zone_id.iloc[0], split=split,
                                           bins=len(group), mean=round(float(group.occupancy.mean()), 4),
                                           empty=int(group.occupancy.eq(0).sum())))
    (out / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series", type=Path, default=SERIES)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    run(**vars(parser.parse_args()))
