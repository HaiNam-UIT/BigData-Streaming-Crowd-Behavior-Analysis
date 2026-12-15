"""GD4.4 offline export and reconciliation with frozen GD4.3 replays."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ai_service.config import load_yaml
from ai_service.preprocessing import ReplayTimeline
from evaluation.check_ownership import project, reference
from evaluation.check_recovery import session, worker
from evaluation.evaluate_plaza import original_line_settings
from evaluation.plaza_crossings import crossings, session_tracks, worker_tracks
from evaluation.plaza_footpoints import TICKS
from spatial.overlap import PlazaMap
from spatial.ownership import Ownership
from spatial.plaza import ROOT, CAMERAS
from spatial.recovery import LAG, OverlapRecovery, SECONDARY
from spatial.timeseries import aggregate, assign, layout, windows

RUNS = ROOT / "artifacts/runs"


def reconcile(ticks, points, previous, zones):
    old = previous.set_index("tick")
    new = ticks.set_index("tick")
    pd.testing.assert_index_equal(old.index, new.index, exact=False)
    for key, field in (("complete", "complete"), ("total", "after"), ("added", "added")):
        pd.testing.assert_series_equal(new[key], old[field], check_names=False, check_dtype=False)
    valid = new[new.complete]
    if new.loc[~new.complete, ["total", "added", "unassigned", *zones.values()]].notna().any().any():
        raise ValueError("Incomplete ticks must have null counts")
    if not points.tick.isin(valid.index).all() or not (
            valid[list(zones.values())].sum(axis=1) + valid.unassigned == valid.total).all():
        raise ValueError("Zone conservation failed")
    for column, expected in (("source_camera", old.loc[valid.index, list(CAMERAS)]),
                             ("zone_id", valid[list(zones.values())])):
        table = points.groupby(["tick", column]).size().unstack(fill_value=0)
        actual = table.reindex(index=valid.index, columns=expected.columns, fill_value=0)
        np.testing.assert_array_equal(actual.to_numpy(), expected.to_numpy())
    np.testing.assert_array_equal(points.groupby("tick").recovered.sum().reindex(valid.index, fill_value=0),
                                  valid.added)


def export(out, samples, tracks, span, previous, owner, recovery, clocks, geometry, mapping, run_id):
    zones, lines, routes = mapping
    ticks, points = aggregate(samples, span, clocks, owner, recovery, zones)
    events = crossings(tracks, geometry, clocks, run_id)
    series, local, edges = windows(ticks, events, clocks, zones, lines, routes)
    if (series.person_ticks.sum() + ticks.unassigned.sum() != ticks.total.sum()
            or local.observed_crossings.sum() != events.frame_id.count()):
        raise ValueError("Window totals differ from observations")
    out.mkdir(parents=True, exist_ok=True)
    for name, df in (("ticks", ticks), ("points", points), ("crossings", events)):
        df.to_parquet(out / f"{name}.parquet", index=False)
    reconcile(pd.read_parquet(out / "ticks.parquet"), pd.read_parquet(out / "points.parquet"),
              pd.read_parquet(previous), zones)
    for name, df in (("zones", series), ("lines", local), ("routes", edges)):
        df.to_csv(out / f"{name}_10s.csv", index=False)
    summary = dict(session_id=run_id, start_tick=span.start, stop_tick=span.stop,
                   complete_ticks=int(ticks.complete.sum()), missing=ticks.loc[
                       ~ticks.complete, ["tick", "missing_cameras"]].to_dict("records"),
                   total=len(points), added=int(points.recovered.sum()),
                   different_owner=int((points.owner_camera.notna() &
                                        points.owner_camera.ne(points.source_camera)).sum()),
                   unassigned=int(ticks.unassigned.sum()), zone_rows=len(series),
                   complete_zone_rows=int(series.complete.sum()), local_rows=len(local),
                   complete_local_rows=int(local.complete.sum()), route_rows=len(edges),
                   crossings=int(events.frame_id.count()), unresolved=int(events.frame_id.isna().sum()),
                   per_camera={})
    for cam, zone in zones.items():
        flow = local[local.camera_id == cam].groupby("direction").observed_crossings.sum()
        summary["per_camera"][cam] = dict(zone=zone, person_ticks=int(ticks[zone].sum()),
                                           mean=round(float(ticks[zone].mean()), 4),
                                           peak=int(ticks[zone].max()), directions=flow.to_dict())
    return summary


def check_labels(world, owner, recovery, zones, feet, annotations, frozen):
    raw = json.loads(feet.read_bytes())
    if raw["sha256"] != frozen["sha256"] or set(raw["cameras"]) != set(CAMERAS):
        raise ValueError("Wrong detector or cameras")
    errors, history = [], {}
    moved = unassigned = predicted = ref_count = 0
    uncovered = []
    for tick in TICKS[200:]:
        truth, seen = reference(world, annotations, tick)
        ref = truth[np.logical_or.reduce(list(seen.values()))]
        views = {c: project(world, c, raw["cameras"][c][str(tick)]) for c in CAMERAS}
        fused, extra = recovery.fuse(owner, views, history, tick)
        history = {tick: views[SECONDARY]}
        counts, records = assign(owner, fused, len(extra), zones, tick)
        codes = owner.lookup(ref)
        labels = np.bincount(codes, minlength=len(CAMERAS) + 1)
        for x, y in ref[codes == 0]:
            uncovered.append(dict(tick=tick, x_m=round(x, 4), y_m=round(y, 4)))
        moved += sum(target is not None and source != target for _, source, target, *_ in records)
        predicted += counts["total"]
        ref_count += len(ref)
        unassigned += int(labels[0])
        errors.append([counts["total"] - len(ref)] +
                      [counts[zones[c]] - labels[i] for i, c in enumerate(CAMERAS, 1)])
    mae = np.abs(errors).mean(axis=0)
    baseline = frozen["test"]["0.5"]["after"]["plaza"]
    if (predicted, ref_count, mae[0]) != (baseline["predicted"], baseline["reference"], baseline["count_mae"]):
        raise ValueError("Label comparison differs from GD4.3")
    return dict(ticks=len(errors), model=raw["model"], predicted=predicted, reference=ref_count,
                reference_unassigned=unassigned, uncovered=uncovered,
                different_owner=moved, plaza_mae=float(mae[0]),
                zone_mae=dict(zip([zones[c] for c in CAMERAS], mae[1:].tolist())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=RUNS)
    parser.add_argument("--output", type=Path, default=RUNS / "gd44")
    parser.add_argument("--worker", type=Path, nargs="+", help="GD3 worker frames.jsonl files")
    parser.add_argument("--check-labels", action="store_true")
    args = parser.parse_args()
    runs, out = args.runs, args.output
    prior = runs / "gd43_residual"
    frozen = json.loads((ROOT / "docs/gd4-3-residual.json").read_bytes())
    world = PlazaMap()
    owner = Ownership(world, frozen["priority"])
    recovery = OverlapRecovery(**frozen["config"])
    # Reproduce the frozen YOLO11n and worker reports used by review_cam07.
    geometry = original_line_settings(load_yaml(ROOT / "configs/geometry.yaml"))
    mapping = layout(geometry, load_yaml(ROOT / "configs/verified_routes.yaml"))
    source = load_yaml(ROOT / "producer/video_sources.yaml")
    if (source["site_id"] != world.site or source["session_id"] != world.session
            or source["timeline"]["fps"] != 10 or frozen["lag_ticks"] != LAG):
        raise ValueError("Wrong timeline or recovery lag")
    clocks = {c: ReplayTimeline.from_config(source["timeline"], c) for c in CAMERAS}
    meta = json.loads((runs / "gd42/report.json").read_bytes())
    tracks = session_tracks(runs / "full_35m_7cam", clocks, geometry, meta)
    areas = {mapping[0][c]: round(float((owner.grid == i).sum()) * owner.step**2, 4)
             for i, c in enumerate(CAMERAS, 1)}
    result = dict(site_id=world.site, fps=10, window_seconds=10, verified_routes=len(mapping[2]),
                  grid_step_m=owner.step, exclusive_area_m2=areas,
                  session_model="yolo11n", worker={}, recovery="docs/gd4-3-residual.json")
    result["session"] = export(out / "gd42", session(world, runs / "gd42"), tracks,
                               range(source["timeline"]["ticks"]), prior / "gd42.parquet",
                               owner, recovery, clocks, geometry, mapping, world.session)
    for path in args.worker or []:
        name = path.parents[1].name
        verified = json.loads((path.parents[1] / "verified.json").read_bytes())
        if verified["session"] != name or name in result["worker"]:
            raise ValueError("Unexpected worker session")
        report = export(out / name, worker(world, path), worker_tracks(path, clocks),
                        range(verified["start_tick"], verified["start_tick"] + verified["ticks"]),
                        prior / f"{name}.parquet", owner, recovery, clocks, geometry, mapping, name)
        for cam, row in report["per_camera"].items():
            if row["directions"] != verified["per_camera"][cam]["directions"]:
                raise ValueError(f"Crossings differ from worker for {name} {cam}")
        result["worker"][name] = report
    if args.check_labels:
        result["labels"] = check_labels(world, owner, recovery, mapping[0], prior / "feet.json",
                                        runs / "gd41/annotations_positions", frozen)
    (out / "report.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
