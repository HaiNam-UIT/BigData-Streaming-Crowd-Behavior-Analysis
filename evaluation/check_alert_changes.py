"""Verify the GD5.3 fixed replay against source ticks, confirmations and reviewed onsets."""
import json
from pathlib import Path
from argparse import ArgumentParser

import numpy as np
import pandas as pd

from evaluation.check_gd51 import require
from evaluation.replay_alerts import SERIES, OUTPUT, UPDATED
from spatial.plaza import ROOT, CAMERAS

KEY = ["camera_id", "alert_type", "window_end_tick"]
PRIORITY = {"X07", "X08", "X24", "X28", "G2", "G3", "G4", "G5"}


def check(series, confirmations, out):
    summary = json.loads((out / "report.json").read_bytes())
    config = summary["config"]
    wait = config["replay"]["allowed_lateness_ticks"]
    ticks = pd.read_parquet(series / "ticks.parquet")
    pts = pd.read_parquet(series / "points.parquet")
    raw = pd.read_csv(confirmations)
    events = raw[raw.direction.isin(["FORWARD", "REVERSE"])]
    end = len(ticks)//100*100
    accepted = events[(events.tick < end) & (events.confirmed_tick < (events.tick//100+1)*100+wait)]
    windows = pd.read_csv(out / "windows.csv", keep_default_na=False)
    alerts = pd.read_csv(out / "alerts.csv")
    require(len(alerts) == summary["alerts"] and alerts.alert_id.is_unique, "Bad alert keys")
    require(len(accepted) == summary["yellow_confirmed"], "Incorrect late count")
    require(set(windows.camera_id) == set(CAMERAS), "Camera coverage")
    np.testing.assert_array_equal(alerts.emitted_tick, alerts.window_end_tick +
                                  alerts.alert_type.eq("POSSIBLE_COUNTERFLOW").astype(int)*wait)
    areas = json.loads((ROOT / "docs/gd4-4.json").read_bytes())["exclusive_area_m2"]
    for cam, group in windows.groupby("camera_id"):
        zone = group.zone_id.iloc[0]
        np.testing.assert_array_equal(group.start_tick, np.arange(0, len(ticks), 100))
        w = group[group.start_tick < end]
        values = ticks[zone].iloc[:end].to_numpy(dtype=float, na_value=np.nan).reshape(-1, 100)
        np.testing.assert_array_equal(w.valid_ticks, np.isfinite(values).sum(axis=1))
        people = pd.Series(np.nanmean(values, axis=1))
        np.testing.assert_allclose(w.occupancy.astype(float), people)
        local = accepted[accepted.camera_id == cam]
        counts = [pd.Series(np.histogram(local.tick[local.direction == direction],
                                         bins=np.arange(0, end+1, 100))[0])
                  for direction in ("FORWARD", "REVERSE")]
        f, r = counts
        np.testing.assert_array_equal(w.forward.astype(float), f)
        np.testing.assert_array_equal(w.reverse.astype(float), r)
        hist = config["history_bins"]
        base = people.shift().rolling(hist).mean()
        cfg = config["density_spike"]
        density = ((people >= cfg["min_ratio"]*base) & (people-base >= cfg["min_gain_people"])
                   & (people-base >= cfg["min_gain_per_m2"]*areas[zone]))
        cfg = config["counterflow"]
        a, b = [x.shift().rolling(hist).sum() for x in counts]
        flow = (a+b >= cfg["min_history_crossings"]) & (
            ((a >= cfg["dominant_share"]*(a+b)) & (r > f) & (r >= cfg["min_opposite"])) |
            ((b >= cfg["dominant_share"]*(a+b)) & (f > r) & (f >= cfg["min_opposite"])))
        for kind, active in (("DENSITY_SPIKE", density), ("POSSIBLE_COUNTERFLOW", flow)):
            np.testing.assert_array_equal(active, w.active.str.contains(kind))
            onset = active & ~active.shift(fill_value=False)
            expected = (np.flatnonzero(onset)+1)*100
            observed = alerts[(alerts.camera_id == cam) & (alerts.alert_type == kind)]
            np.testing.assert_array_equal(expected, observed.window_end_tick)
    cfg = config["gathering"]
    for row in alerts[alerts.alert_type == "POSSIBLE_GATHERING"].itertuples():
        xy = json.loads(row.center_m)
        for start in range(row.context_start_tick, row.window_end_tick, 100):
            g = pts[(pts.zone_id == row.zone_id) & pts.tick.between(start, start+99)]
            near = np.hypot(g.x_m-xy[0], g.y_m-xy[1]) <= cfg["radius_m"]
            require((g[near].groupby("tick").size() >= cfg["min_people"]).sum() >= cfg["min_ticks"],
                    "Gathering lacks sustained spatial support")
    old = pd.read_csv(ROOT / "docs/gd5-3-review.csv").rename(columns={"emitted_tick": "window_end_tick"})
    extra = pd.read_csv(ROOT / "docs/gd5-3-candidates.csv").rename(
        columns={"camera": "camera_id", "kind": "alert_type", "end": "window_end_tick"})
    delta = old[KEY+["number"]].merge(alerts[KEY+["emitted_tick", "group_id"]], on=KEY,
                                     how="outer", indicator=True)
    delta = delta.merge(extra[KEY+["id"]], how="left", on=KEY)
    delta["change"] = delta.pop("_merge").map({"left_only": "removed", "right_only": "added", "both": "retained"})
    for col in ("number", "emitted_tick"):
        delta[col] = delta[col].astype("Int64")
    delta.to_csv(out / "comparison.csv", index=False)
    print("Verified all camera windows and emitted alerts", delta.change.value_counts().to_dict())
    print("Priority matches", sorted(set(delta.id.dropna()) & PRIORITY))
    return delta


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--series", type=Path, default=SERIES)
    parser.add_argument("--confirmations", type=Path, default=OUTPUT / "confirmations.csv")
    parser.add_argument("--out", type=Path, default=UPDATED)
    check(**vars(parser.parse_args()))
