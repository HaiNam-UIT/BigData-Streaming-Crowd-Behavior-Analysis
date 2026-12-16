"""Chronological splits and gap-safe sequences for the synchronized Plaza series."""
import numpy as np
import pandas as pd

STEP = 100  # 10 s at 10 fps
MINUTE = 6
GROUPS = ("train", "val", "test")
FEATURES = {"zones": ["occupancy", "peak", "density_m2"],
            "lines": ["IN", "OUT", "FORWARD", "REVERSE"]}


def partitions(size):
    ends = (0, 3*size//5, 4*size//5, size)
    return {name: (start, stop) for name, start, stop in zip(GROUPS, ends, ends[1:])}


def partition_table(frame):
    """Split on the unfiltered timeline. Never compress gaps or join different sessions."""
    axis = np.sort(frame.start_tick.unique())
    if (any(frame[k].nunique(dropna=False) != 1 for k in ("site_id", "session_id") if k in frame)
            or len(axis) < 60 or axis[0] != 0 or not np.all(np.diff(axis) == STEP)
            or frame.camera_id.isna().any() or not pd.api.types.is_bool_dtype(frame.complete)
            or frame.complete.isna().any()
            or frame.duplicated(["camera_id", "start_tick"]).any()
            or not frame.groupby("camera_id").size().eq(len(axis)).all()):
        raise ValueError("Expected a full rectangular 10 s timeline")
    labels = np.empty(len(axis), dtype=object)
    for name, (start, stop) in partitions(len(axis)).items():
        labels[start:stop] = name
    result = frame.sort_values(["camera_id", "start_tick"]).reset_index(drop=True)
    result["split"] = labels[result.start_tick.to_numpy(dtype=int)//STEP]
    return result


def zone_features(zones, areas):
    frame = partition_table(zones.rename(columns={"owner_camera": "camera_id"}))
    frame["area_m2"] = frame.zone_id.map(areas)
    if not frame.area_m2.gt(0).all() or not np.isfinite(frame.area_m2).all():
        raise ValueError("Unknown or empty exclusive zone")
    frame["density_m2"] = frame.occupancy / frame.area_m2
    if frame.loc[~frame.complete, ["occupancy", "peak"]].notna().any().any():
        raise ValueError("Incomplete occupancy must stay null")
    # A change in completeness starts a new run, including after a missing bin.
    frame["run"] = (~frame.complete).groupby(frame.camera_id).cumsum()
    groups = frame.groupby(["camera_id", "split", "run"]).occupancy
    for minutes in (1, 5):
        n = minutes * MINUTE
        frame[f"lag_{minutes}m"] = groups.shift(n)
        frame[f"mean_{minutes}m"] = groups.transform(lambda x: x.rolling(n).mean())
    frame["delta_1m"] = frame.occupancy - frame.lag_1m
    return frame


def line_features(zones, lines, events):
    """Available counts use confirmation time. Targets use original crossing time."""
    keys = ["camera_id", "start_tick"]
    flow = zones[keys + ["stop_tick", "split", "complete", "run"]].copy()
    by_tick = flow.set_index(keys)
    confirmed = events.confirmed_tick
    if (confirmed < events.tick).any() or not np.isfinite(confirmed).all():
        raise ValueError("Invalid confirmation time")
    event_bins = events.tick // STEP * STEP
    known_bins = confirmed // STEP * STEP
    origin = pd.MultiIndex.from_arrays([events.camera_id, event_bins])
    arrival = pd.MultiIndex.from_arrays([events.camera_id, known_bins])
    left, right = by_tick.loc[origin], by_tick.loc[arrival]
    same_split = left.split.to_numpy() == right.split.to_numpy()
    same_run = left.run.to_numpy() == right.run.to_numpy()
    keep = same_split & same_run & left.complete.to_numpy() & right.complete.to_numpy()
    counts = (events.assign(start_tick=known_bins).loc[keep]
              .groupby(keys + ["direction"]).size().unstack(fill_value=0))
    live = counts.reindex(index=by_tick.index, columns=FEATURES["lines"], fill_value=0)
    flow[FEATURES["lines"]] = live.to_numpy(dtype=float)
    flow.loc[~flow.complete, FEATURES["lines"]] = np.nan
    targets = lines[lines.line_type == "flow"].groupby(keys).crossings.sum(min_count=2)
    flow["target_flow"] = targets.reindex(by_tick.index).to_numpy(dtype=float)
    # A label confirmed after the split or outage would use evidence from the next block.
    unsafe = (~same_split | ~same_run | ~right.complete.to_numpy()) & events.direction.isin(
        ["FORWARD", "REVERSE"]).to_numpy()
    invalid = by_tick.index.isin(origin[unsafe]) & flow.complete.to_numpy()
    flow.loc[~flow.complete | invalid, "target_flow"] = np.nan
    flow["flow_confirmed"] = flow.FORWARD + flow.REVERSE
    groups = flow.groupby(["camera_id", "split", "run"])
    for minutes in (1, 5):
        n = minutes * MINUTE
        flow[f"flow_lag_{minutes}m"] = groups.flow_confirmed.shift(n)
        for field in ("IN", "OUT", "flow_confirmed"):
            flow[f"{field}_{minutes}m"] = groups[field].transform(lambda x: x.rolling(n).sum())
    delays = confirmed - events.tick
    return flow, dict(events=len(events), late_bins=int((known_bins != event_bins).sum()),
                      max_delay_ticks=int(delays.max()) if len(delays) else 0,
                      cross_split=int((~same_split).sum()),
                      excluded_inputs=int((~keep).sum()), unsafe_target_bins=int(invalid.sum()))


def sequences(frame, kind, history=MINUTE, horizon=MINUTE):
    """Return a keyed sample index and unscaled arrays. Stop ticks are exclusive."""
    if history < 1 or horizon < 1:
        raise ValueError("History and horizon must be positive")
    features = FEATURES[kind]
    target = "occupancy" if kind == "zones" else "target_flow"
    rows, past, future = [], [], []
    for (camera, split), group in frame.groupby(["camera_id", "split"], sort=False):
        group = group.sort_values("start_tick")
        ticks = group.start_tick.to_numpy()
        if not np.all(np.diff(ticks) == STEP):
            raise ValueError("Do not drop missing bins before slicing")
        x = group[features].to_numpy(dtype=float)
        y = group[target].to_numpy(dtype=float)
        valid = group.complete.to_numpy(dtype=bool)
        for i in range(history, len(group) - horizon + 1):
            start, stop = i-history, i+horizon
            if (not valid[start:stop].all() or not np.isfinite(x[start:i]).all()
                    or not np.isfinite(y[i:stop]).all()):
                continue
            rows.append((split, camera, ticks[start], ticks[i], ticks[stop-1]+STEP))
            past.append(x[start:i])
            future.append(y[i:stop])
    index = pd.DataFrame(rows, columns=["split", "camera_id", "history_start_tick", "target_start_tick",
                                        "target_stop_tick"])
    x = np.asarray(past, dtype=float).reshape(-1, history, len(features))
    y = np.asarray(future, dtype=float).reshape(-1, horizon)
    if kind == "zones":
        index["mean_occupancy"] = y.mean(axis=1)
        index["end_occupancy"] = y[:, -1]
    else:
        index["flow_crossings"] = y.sum(axis=1)
    return index, x, y
