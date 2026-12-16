"""Verify the full GD5.4 replay and compare flags with frozen rules, without treating them as labels."""
import argparse
from datetime import datetime
import json
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

import joblib
import numpy as np
import pandas as pd

from streaming.rules import RuleState, Window, cluster_ticks
from training.train_gd54 import OUT, UPDATED, SERIES, ROOT, FEATURES, KEY, digest


def times(values):
    return {p: round(float(np.percentile(values, q)), 3) for p, q in [("p50", 50), ("p95", 95)]}


def summarize(df):
    return dict(rows=len(df), scored=int(df.score.notna().sum()), flags=int(df.flag.sum()),
                ai_starts=int(df.ai_start.sum()), rule_starts=int(df.rule.sum()),
                common_starts=int((df.rule & df.ai_start).sum()),
                rule_active=int(df.rule_active.sum()), both_active=int((df.rule_active & df.flag).sum()),
                flagged_rule_starts=int((df.rule & df.flag).sum()))


def starts(df):
    """Mark the first flagged window after a gap or a cleared flag in each camera."""
    ordered = df.sort_values(KEY)
    groups = ordered.groupby("camera_id")
    consecutive = groups.start_tick.diff().eq(100)
    previous = groups.flag.shift(fill_value=False)
    return (ordered.flag & ~(consecutive & previous)).reindex(df.index)


def compare_cpu(frame, model, threshold):
    """Both decisions consume prepared inputs. No file access, feature extraction or Spark in timings."""
    config = json.loads((UPDATED / "report.json").read_bytes())["config"]
    areas = json.loads((ROOT / "docs/gd4-4.json").read_bytes())["exclusive_area_m2"]
    points = pd.read_parquet(SERIES / "points.parquet")
    disks = {}
    for (zone, t), group in points.groupby(["zone_id", points.tick // 100 * 100]):
        disks[t, zone] = cluster_ticks(group.tick.to_numpy(), group[["x_m", "y_m"]].to_numpy(),
                                      config["gathering"])
    clock = SimpleNamespace(fps=10, ticks=20983, epoch=datetime(1970, 1, 1))
    states = {}
    rule_ms, ai_ms = [], []
    windows = pd.read_csv(UPDATED / "windows.csv").set_index(KEY)
    for t, group in frame.groupby("start_tick"):
        if group.status.eq("partial").all():
            continue
        ready = []
        for row in group.itertuples():
            cam, zone = row.camera_id, row.zone_id
            if cam not in states:
                states[cam] = RuleState(config, clock, "PLAZA_01", "session_001", cam, zone, "flow", areas[zone])
            w = windows.loc[(t, cam), :]
            ready.append((states[cam], Window(t, w.occupancy, int(w.forward), int(w.reverse),
                                              disks.get((t, zone), {}), w.valid_ticks, w.line_ticks)))
        start = perf_counter()
        hits = [bool(state.update(t, window)) for state, window in ready]
        duration = (perf_counter()-start) * 1000
        np.testing.assert_array_equal(hits, group.rule)
        if not group.status.eq("scored").all():
            continue
        matrix = group[FEATURES].to_numpy()
        start = perf_counter()
        flags = -model.score_samples(matrix) > threshold
        ai_ms.append((perf_counter()-start) * 1000)
        rule_ms.append(duration)
        np.testing.assert_array_equal(flags, group.flag)
    return dict(groups=len(ai_ms), rules_ms=times(rule_ms), forest_ms=times(ai_ms))


def check(out):
    meta = json.loads((out / "model.json").read_bytes())
    run = json.loads((out / "stream.json").read_bytes())
    if not (meta["windows_sha256"] == digest(UPDATED / "windows.csv")
            and meta["model_sha256"] == run["model_sha256"] == digest(out / "forest.joblib")):
        raise ValueError("Different model or baseline")
    samples = pd.read_parquet(out / "inputs")
    preds = pd.read_parquet(out / "predictions")
    batches = run["batches"]
    if (sum(b["rows"] for b in batches) != len(samples) or run["restart_rows"] != 0 or
            len(samples) != 1470 or len(preds) != len(samples)):
        raise ValueError("Incomplete stream")
    merged = samples.merge(preds, on=KEY+["zone_id", "status"], how="outer", validate="one_to_one",
                           indicator=True).sort_values(KEY)
    if not merged.pop("_merge").eq("both").all():
        raise ValueError("Inconsistent keys")
    forest = joblib.load(out / "forest.joblib")
    mask = merged.status.eq("scored")
    np.testing.assert_array_equal(mask, merged.score.notna())
    scores = -forest.score_samples(merged.loc[mask, FEATURES].to_numpy())
    np.testing.assert_allclose(scores, merged.loc[mask, "score"], atol=1e-12, rtol=0)
    np.testing.assert_array_equal(merged.score.gt(meta["threshold"]), merged.flag)
    alerts = pd.read_csv(UPDATED / "alerts.csv")
    alerts["start_tick"] = alerts.window_end_tick - 100
    rule = alerts.groupby(KEY).alert_type.agg("|".join).reset_index()
    merged = merged.merge(rule, how="left", on=KEY, validate="one_to_one")
    merged["rule"] = merged.alert_type.notna()
    if len(alerts) != 62 or merged.rule.sum() != len(rule):
        raise ValueError("Unexpected rule results")
    active = pd.read_csv(UPDATED / "windows.csv", usecols=KEY + ["active"])
    merged = merged.merge(active, on=KEY, validate="one_to_one")
    merged["rule_active"] = merged.active.notna()
    merged["ai_start"] = starts(merged)
    cpu = compare_cpu(merged, forest, meta["threshold"])
    stats = dict(model=meta, spark=run["spark"], rows=len(merged), verified_scores=len(scores),
                 full=summarize(merged), cameras={cam: summarize(g) for cam, g in merged.groupby("camera_id")},
                 splits={s: summarize(g) for s, g in merged.loc[merged.isolated].groupby("split")},
                 by_rule={name: dict(starts=len(g), flagged=int(g.flag.sum()))
                          for name, g in merged.groupby("alert_type")},
                 cpu=cpu, batches=len(batches), first_batch_ms=batches[0]["ms"],
                 later_batches_ms=times([b["ms"] for b in batches[1:]]),
                 restart_rows=run["restart_rows"], labels_available=False)
    merged["end_time"] = merged.start_tick.map(lambda t: f"{(t+100)//600:02d}:{(t+100)//10%60:02d}")
    merged.loc[merged.status.eq("partial"), "end_time"] = "34:58.3"
    merged.to_csv(out / "comparison.csv", index=False)
    merged.loc[merged.flag | merged.rule_active, ["camera_id", "zone_id", "end_time", "split", "isolated", "score",
               "flag", "ai_start", "alert_type", "active", "occupancy", "delta", "flow", "net", "concentration"]].to_csv(
                   out / "review.csv", index=False, float_format="%.6f")
    (out / "report.json").write_text(json.dumps(stats, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    check(parser.parse_args().out)
