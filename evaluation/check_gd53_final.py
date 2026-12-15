"""Recheck the 32 flagged GD5.3 windows and the two CAM07 disks, without changing alerts."""
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd

from ai_service.config import load_yaml
from evaluation.replay_alerts import ROOT, RULES, RUNS, UPDATED
from streaming.rules import RuleState, Window, cluster_ticks, select_centers


def probe(cfg, counts, events, row, end, area):
    # Rebase this phase to 0. Evaluate the condition, irrespective of alert suppression.
    start = end - 100 * (1 + cfg["history_bins"])
    clock = SimpleNamespace(fps=10, ticks=end, epoch=pd.Timestamp("1970-01-01"))
    state = RuleState(cfg, clock, "plaza", "probe", row.camera, row.zone, "flow", area)
    history = []
    for t in range(start, end, 100):
        ticks = counts[t:t+100]
        if len(ticks) != 100 or not np.isfinite(ticks).all():
            raise ValueError(f"Incomplete probe {row.id} at {t}")
        selected = events[(events[:, 0] >= t) & (events[:, 0] < t+100)
                          & (events[:, 1] < t+100+cfg["replay"]["allowed_lateness_ticks"])]
        f = int(selected[:, 2].sum())
        window = Window(t-start, float(ticks.mean()), f, len(selected)-f, {})
        state.update(t-start, window)
        history.append(window)
    if row.kind == "DENSITY_SPIKE":
        prev = sum(v.occupancy for v in history[:-1]) / (len(history)-1)
        detail = f"{prev:.3f} → {window.occupancy:.2f}"
    else:
        f0 = sum(v.forward for v in history[:-1])
        r0 = sum(v.reverse for v in history[:-1])
        detail = f"{f0}/{r0} → {window.forward}/{window.reverse}"
    return row.kind in state.active, detail


def disks(points, cfg):
    bins = []
    for start in [1800, 1900]:
        p = points[(points.zone_id == "Z_SE") & points.tick.between(start, start+99)]
        bins.append(cluster_ticks(p.tick.to_numpy(), p[["x_m", "y_m"]].to_numpy(), cfg))
    shared = bins[0].keys() & bins[1].keys()
    strength = {k: min(b[k] for b in bins) for k in shared}
    return select_centers(strength, cfg["radius_m"]), bins


def main():
    cfg = load_yaml(RULES)
    areas = json.loads((ROOT / "docs/gd4-4.json").read_bytes())["exclusive_area_m2"]
    data = pd.read_csv(ROOT / "docs/gd5-3-candidates.csv")
    rows = data[data.id.str.startswith("X") & ~data.id.isin(["X07", "X08", "X24", "X28"])].copy()
    if len(rows) != 32 or not rows.id.is_unique:
        raise ValueError("Expected 32 distinct candidates")
    windows = pd.read_csv(UPDATED / "windows.csv").fillna({"active": ""})
    rows["zone"] = rows.camera.map(windows.groupby("camera_id").zone_id.first())
    alerts = pd.read_csv(UPDATED / "alerts.csv")
    masks = {}
    group_rows = []
    for model, path in [("v7", RUNS / "gd51/confirmations.csv"), ("yolo11n", RUNS / "gd53_review/y11.csv")]:
        folder = RUNS / "cam07_review" / model / "series"
        ticks = pd.read_parquet(folder / "ticks.parquet")
        np.testing.assert_array_equal(ticks.tick, np.arange(len(ticks)))
        crossings = pd.read_csv(path)
        crossings = crossings[crossings.direction.isin(["FORWARD", "REVERSE"])].copy()
        crossings["f"] = (crossings.direction == "FORWARD").astype(int)
        local = {cam: g[["tick", "confirmed_tick", "f"]].to_numpy()
                 for cam, g in crossings.groupby("camera_id")}
        masks[model] = []
        details = []
        for row in rows.itertuples():
            counts = ticks[row.zone].where(ticks.complete).to_numpy(dtype=float)
            scan = [probe(cfg, counts, local[row.camera], row, row.end + offset, areas[row.zone])
                    for offset in range(-50, 51, 10)]
            details.append(scan[5][1])
            masks[model].append([v for v, _ in scan])
            if model == "v7":
                for offset, (active, _) in zip(range(-50, 51, 10), scan):
                    end = row.end + offset
                    if end % 100 == 0:
                        w = windows[(windows.camera_id == row.camera) & (windows.start_tick == end-100)]
                        if (row.kind in w.active.item().split("|")) != active:
                            raise ValueError(f"Aligned replay disagreement {row.id} {end}")
        rows[model] = details
        masks[model] = np.array(masks[model])
        rows[model + "_hit"] = masks[model][:, 5]
        rows[model + "_phases"] = masks[model].sum(axis=1)
        points = pd.read_parquet(folder / "points.parquet", filters=[("tick", ">=", 1800), ("tick", "<", 2000)])
        for radius in [1.5, 1.4]:
            group = dict(cfg["gathering"], radius_m=radius)
            centers, _ = disks(points, group)
            _, support = disks(points, dict(group, min_ticks=1))
            if radius == 1.5 and centers != [(3, 4), (4, 7)]:
                raise ValueError(f"Unexpected CAM07 centers for {model} at 03:20")
            for c in sorted(set(centers) | {(3, 4), (4, 7)}):
                group_rows.append(dict(model=model, radius_m=radius, x_m=c[0], y_m=c[1],
                                       first_ticks=support[0].get(c, 0), second_ticks=support[1].get(c, 0),
                                       selected=c in centers))
    rows["both_phases"] = (masks["v7"] & masks["yolo11n"]).sum(axis=1)
    rows["overlaps_end_tick"] = [
        "|".join(map(str, alerts.loc[(alerts.camera_id == r.camera) & (alerts.alert_type == r.kind)
                                      & ((alerts.window_end_tick-r.end).abs() < 100), "window_end_tick"]))
        for r in rows.itertuples()]
    out = RUNS / "gd53_final"
    out.mkdir(exist_ok=True)
    checks = rows.drop(columns=["sources", "note", "priority"])
    checks.to_csv(out / "checks.csv", index=False)
    groups = pd.DataFrame(group_rows)
    groups.to_csv(out / "groups.csv", index=False)
    print(groups.to_string(index=False))
    reference = pd.read_csv(ROOT / "docs/gd5-3-final.csv", keep_default_na=False)
    pd.testing.assert_frame_equal(checks.reset_index(drop=True), reference[checks.columns])
    print("Reproduced all 32 windows.")
    print(rows.drop(columns=["camera", "kind", "sources", "note", "priority", "frame_start",
                             "frame_stop", "zone", "end"]).to_string(index=False))


if __name__ == "__main__":
    main()
