"""Replay count uncertainty on saved V7 observations, leaving GD5.3 unchanged."""
import json
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from types import SimpleNamespace

import numpy as np
import pandas as pd

from ai_service.config import load_yaml
from spatial.ownership import Ownership
from spatial.plaza import CAMERAS, ROOT
from streaming.contracts import encode_event
from streaming.count_uncertain import AlertDisplay, CountQuality

RUNS = ROOT / "artifacts/runs"
OUT = RUNS / "count_uncertain"
FIXED = RUNS / "gd53_fixed"
POLICY = ROOT / "configs/count_uncertain.yaml"


def missing_tracks(data, valid, cfg):
    """Absence in the entire source view, not just departure from the zone."""
    gap = cfg["loss_gap_ticks"]
    d = data.sort_values(["track_id", "tick"])
    ids = d.groupby("track_id").tick
    n = cfg["loss_min_observations"]
    recent = d.tick - ids.shift(n-1) == n-1
    ends = d.owned & recent & (ids.shift(-1).fillna(len(valid)) - d.tick > gap)
    at = d.loc[ends, "tick"].to_numpy(dtype=int) + gap
    at = at[at < len(valid)]
    gaps = np.r_[0, np.cumsum(~valid)]
    at = at[gaps[at+1] == gaps[at-gap-n+1]]
    # At most one expiration per track in a span no longer than the loss gap.
    if cfg["loss_span_ticks"] > gap:
        raise ValueError("Loss span exceeds track gap")
    counts = pd.Series(np.bincount(at, minlength=len(valid)))
    return counts.rolling(cfg["loss_span_ticks"], min_periods=1).sum().to_numpy(dtype=int)


def evidence(cfg, valid):
    folder = RUNS / "gd44_v7/projections"
    with np.load(folder / "masks.npz") as maps:
        world = SimpleNamespace(step=float(maps["step_m"].item()), zones=maps["zones"])
    priority = json.loads((ROOT / "docs/gd4-3-residual.json").read_bytes())["priority"]
    owner = Ownership(world, priority)
    pts = pd.read_parquet(RUNS / "cam07_review/v7/series/points.parquet")
    xy = pts[["x_m", "y_m"]].to_numpy()
    pts["coverage"] = owner.lookup(xy, coverage=True)
    result = {}
    for i, cam in enumerate(CAMERAS, 1):
        d = pd.read_parquet(folder / (cam+".parquet"),
                            columns=["tick", "track_id", "zone_id", "x_m", "y_m"])
        if d.duplicated(["track_id", "tick"]).any() or not d.tick.between(0, len(valid)-1).all():
            raise ValueError("Invalid projection timeline")
        in_zone = d.zone_id.notna()
        d["owner"] = 0
        coords = d.loc[in_zone, ["x_m", "y_m"]].to_numpy()
        covered = (owner.lookup(coords, coverage=True) & (1 << (i-1))) != 0
        d.loc[in_zone, "owner"] = np.where(covered, owner.lookup(coords), 0)
        d["owned"] = d.owner.eq(i)
        loss = missing_tracks(d, valid, cfg)
        result[cam] = {"lost": loss, "peers": {}}
        for j, target in enumerate(CAMERAS, 1):
            if i == j:
                continue
            # Compare a single peer with the fused estimate on the identical ground cells.
            ticks = d.loc[d.owner.eq(j), "tick"].to_numpy(dtype=int)
            if not len(ticks):
                continue
            shared = pts.owner_camera.eq(target) & ((pts.coverage & (1 << (i-1))) != 0)
            fused = np.bincount(pts.loc[shared, "tick"].to_numpy(dtype=int), minlength=len(valid))
            peer = np.bincount(ticks, minlength=len(valid))
            support = valid & (peer >= cfg["peer_min_people"]) & (peer-fused >= cfg["peer_min_extra"])
            result[cam]["peers"][target] = support
    return result


def replay(windows, signals, cfg):
    rows, events = [], []
    for cam, group in windows.groupby("camera_id"):
        state = CountQuality(cfg)
        display = AlertDisplay(cfg["clear_windows"])
        for w in group.sort_values("start_tick").itertuples():
            t = w.start_tick
            period = slice(t, t+100)
            loss = int(signals[cam]["lost"][period].max())
            votes = {k: int(v["peers"][cam][period].sum()) for k, v in signals.items() if cam in v["peers"]}
            support = max(votes.values(), default=0)
            peer = max(votes, key=votes.get) if support else ""
            status = state.update(t, w.occupancy, complete=w.complete, lost=loss, peer_ticks=support)
            visible = display.update(w.active.split("|") if w.active else [], w.complete, status["active"])
            rows.append(dict(camera_id=cam, zone_id=w.zone_id, start_tick=t, lost_peak=loss,
                             peer=peer, peer_ticks=support, baseline_active=w.active,
                             display_active=visible, **status))
            if status["opened"]:
                end = t+100
                key = f"PLAZA_01/session_001/{cam}/{w.zone_id}/COUNT_UNCERTAIN/{end}"
                events.append(dict(alert_id=sha256(key.encode()).hexdigest(), site_id="PLAZA_01",
                                   zone_id=w.zone_id, timestamp=datetime.fromtimestamp(end/10, timezone.utc).isoformat(),
                                   alert_type="COUNT_UNCERTAIN", severity="info", rule_id="count_uncertain",
                                   message=status["message"], evidence=dict(
                                       camera_id=cam, session_id="session_001", metric="count_drop_fraction",
                                       value=status["drop"], threshold=cfg["drop_fraction"], emitted_tick=end,
                                       reference=status["reference"], count=status["count"], votes=status["votes"],
                                       peak_lost_tracks=loss, peer=peer, peer_ticks=support, delay_s=status["delay_s"])))
    return pd.DataFrame(rows), events


def main():
    cfg = load_yaml(POLICY)
    ticks = pd.read_parquet(RUNS / "cam07_review/v7/series/ticks.parquet")
    np.testing.assert_array_equal(ticks.tick, np.arange(20983))
    valid = ticks.complete.to_numpy(dtype=bool)
    windows = pd.read_csv(FIXED / "windows.csv").fillna({"active": ""})
    expected = {(c, t) for c in CAMERAS for t in range(0, len(valid), 100)}
    if len(windows) != len(expected) or set(zip(windows.camera_id, windows.start_tick)) != expected:
        raise ValueError("Incomplete input")
    for zone, g in windows.sort_values("start_tick").groupby("zone_id"):
        means = ticks[zone].groupby(ticks.tick//100).mean()
        np.testing.assert_allclose(g.occupancy.iloc[:-1], means.iloc[:-1].astype(float))
        np.testing.assert_array_equal(g.complete, ticks.complete.groupby(ticks.tick//100).sum().eq(100))
    signals = evidence(cfg, valid)
    output, events = replay(windows, signals, cfg)
    OUT.mkdir(exist_ok=True, parents=True)
    output.to_csv(OUT / "windows.csv", index=False)
    events.sort(key=lambda e: e["timestamp"])
    with (OUT / "alerts.jsonl").open("wb") as f:
        for event in events:
            f.write(encode_event("congestion-alerts", event)[1]+b"\n")
    tasks = pd.read_csv(FIXED / "review_template.csv")
    if len(tasks) != 490 or not tasks.sample_id.is_unique:
        raise ValueError("Unexpected GD5 review set")
    review = tasks.iloc[:, :9].copy()
    for col in ["occlusion", "undercount", "onset_tick", "reviewer", "notes"]:
        review[col] = ""
    if not (OUT / "blind_template.csv").exists():
        review.to_csv(OUT / "blind_template.csv", index=False)
    mapping = []
    for r in tasks.itertuples():
        part = output[(output.camera_id == r.camera_id) & output.start_tick.between(r.start_tick, r.stop_tick-100)]
        if len(part)*100 != r.stop_tick-r.start_tick:
            raise ValueError("Invalid clip boundary")
        mapping.append(dict(sample_id=r.sample_id, windows=len(part), missing=int(part["count"].isna().sum()),
                            candidates=int(part.candidate.sum()), opened=int(part.opened.sum()),
                            active=int(part.active.sum())))
    table = pd.DataFrame(mapping)
    table.to_csv(OUT / "review_map.csv", index=False)
    controls = {}
    for name, overrides in [("single_vote", {"required_votes": 1}),
                            ("require_rebound", {"require_count_rebound": True})]:
        alternative, alerts = replay(windows, signals, {**cfg, **overrides})
        controls[name] = dict(starts=len(alerts), active_windows=int(alternative.active.sum()))
    by_camera = {cam: dict(with_reference=int(g.reference.notna().sum()), candidates=int(g.candidate.sum()),
                           starts=int(g.opened.sum()), active_windows=int(g.active.sum()))
                 for cam, g in output.groupby("camera_id")}
    stats = dict(config=cfg, rows=len(output), no_data=int(output["count"].isna().sum()),
                 with_reference=int(output.reference.notna().sum()), candidates=int(output.candidate.sum()),
                 starts=len(events), delays_s=[e["evidence"]["delay_s"] for e in events],
                 by_camera=by_camera, controls=controls, active_windows=int(output.active.sum()),
                 segments_incomplete=int(table.missing.gt(0).sum()),
                 review_segments=len(table), mapped_windows=int(table.windows.sum()),
                 segments_with_candidates=int(table.candidates.gt(0).sum()),
                 segments_with_start=int(table.opened.gt(0).sum()), segments_active=int(table.active.gt(0).sum()),
                 verified_occlusions=None, false_alerts=None, baseline_alerts=len(pd.read_csv(FIXED/"alerts.csv")))
    print(output[output.candidate | output.opened | output.closed].to_string(index=False))
    print(stats)
    (OUT / "report.json").write_text(json.dumps(stats, indent=2)+"\n", encoding="utf8")


if __name__ == "__main__":
    main()
