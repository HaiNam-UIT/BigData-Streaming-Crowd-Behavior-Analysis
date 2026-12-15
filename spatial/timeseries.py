"""Disjoint post-fusion zone counts and separately measured line flows."""
from datetime import timedelta

import numpy as np
import pandas as pd

from spatial.plaza import CAMERAS
from spatial.recovery import LAG, SECONDARY

DIRECTIONS = {"boundary": ("IN", "OUT"), "flow": ("FORWARD", "REVERSE")}
KEY = ["camera_id", "line_id", "direction"]


def layout(geometry, registry):
    zones = {z["camera_id"]: z["zone_id"] for z in geometry["zones"]}
    if (len(geometry["zones"]) != len(CAMERAS) or set(zones) != set(CAMERAS)
            or len(set(zones.values())) != len(CAMERAS)
            or any(registry[k] != geometry[k] for k in ("site_id", "session_id"))):
        raise ValueError("Wrong site, session or zone mapping")
    lines, declared = {}, {}
    for line in geometry["lines"]:
        cam, kind = line["camera_id"], line["line_type"]
        if cam not in zones or (kind == "boundary" and line["zone_id"] != zones[cam]):
            raise ValueError("Unknown camera or boundary zone")
        for direction in DIRECTIONS[kind]:
            key = cam, line["line_id"], direction
            if key in lines:
                raise ValueError("Duplicate line")
            lines[key] = kind
            declared[key] = line.get("edge_id")
    routes, edges, pairs = {}, set(), set()
    for route in registry["routes"]:
        key = tuple(route[k] for k in KEY)
        edge, pair = route["edge_id"], (route["from_zone"], route["to_zone"])
        if (lines.get(key) != "flow" or key in routes or edge in edges or pair in pairs
                or declared[key] not in (None, edge)
                or not all(isinstance(v, str) and v.strip() for v in (edge, route["evidence"]))
                or pair[0] == pair[1] or not set(pair) <= set(zones.values())):
            raise ValueError("Invalid or ambiguous verified route")
        routes[key] = route
        edges.add(edge)
        pairs.add(pair)
    return zones, lines, routes


def assign(owner, fused, added, zones, tick):
    """Keep the source even when the final location belongs to another camera."""
    xy = np.concatenate([fused[c] for c in CAMERAS])
    codes = owner.lookup(xy)
    counts = np.bincount(codes, minlength=len(CAMERAS) + 1)
    row = {"unassigned": int(counts[0]), "total": len(xy), "added": added}
    row.update({zones[c]: int(counts[i]) for i, c in enumerate(CAMERAS, 1)})
    points = []
    for cam in CAMERAS:
        start = len(fused[cam]) - added if cam == SECONDARY else len(fused[cam])
        for j, (x, y) in enumerate(fused[cam]):
            code = codes[len(points)]
            target = CAMERAS[code - 1] if code else None
            points.append((tick, cam, target, zones.get(target), x, y, j >= start))
    return row, points


def stamp(clock, tick):
    return (clock.epoch + timedelta(seconds=tick / clock.fps)).isoformat()


def aggregate(samples, span, clocks, owner, recovery, zones):
    rows, points, history = [], [], {}
    for expected, (t, views) in zip(span, samples, strict=True):
        missing = [c for c in CAMERAS if clocks[c].source_frame(t) is None]
        if expected != t or set(views) != set(CAMERAS) - set(missing):
            raise ValueError(f"Unexpected camera coverage at tick {t}")
        row = dict(tick=t, timestamp=stamp(clocks[CAMERAS[0]], t), complete=not missing,
                   missing_cameras=",".join(missing))
        if not missing:
            fused, extra = recovery.fuse(owner, views, history, t)
            data, records = assign(owner, fused, len(extra), zones, t)
            row.update(data)
            points.extend(records)
        rows.append(row)
        history.pop(t - LAG, None)
        if SECONDARY in views:
            history[t] = views[SECONDARY]
    columns = ["tick", "timestamp", "complete", "missing_cameras", "unassigned", "total",
               "added", *zones.values()]
    return (pd.DataFrame(rows, columns=columns).convert_dtypes(),
            pd.DataFrame(points, columns=["tick", "source_camera", "owner_camera", "zone_id",
                                          "x_m", "y_m", "recovered"]))


def windows(ticks, events, clocks, zones, lines, routes):
    clock = clocks[CAMERAS[0]]
    size = round(10 * clock.fps)
    if (not events.tick.isin(ticks.tick).all()
            or not set(events[KEY].itertuples(index=False, name=None)) <= lines.keys()):
        raise ValueError("Unknown crossing tick or direction")
    if any(clocks[cam].source_frame(t) != (None if pd.isna(f) else f)
           for cam, t, f in events[["camera_id", "tick", "frame_id"]].itertuples(index=False, name=None)):
        raise ValueError("Crossing source frame does not match synchronized tick")
    observed = events[events.frame_id.notna()]
    counts = observed.groupby([observed.tick // size, *KEY]).size().to_dict()
    zone_rows, line_rows, route_rows = [], [], []
    for bucket, group in ticks.groupby(ticks.tick // size):
        start = int(bucket) * size
        base = dict(start_tick=start, stop_tick=start + size, timestamp=stamp(clock, start),
                    expected_ticks=size)
        valid = int(group.complete.sum())
        for cam, zone in zones.items():
            series = group.loc[group.complete, zone]
            zone_rows.append(dict(**base, owner_camera=cam, zone_id=zone, valid_ticks=valid,
                                  complete=valid == size, person_ticks=int(series.sum()) if valid else None,
                                  occupancy=series.mean() if valid == size else None,
                                  peak=series.max() if valid == size else None))
        coverage = {c: sum(clocks[c].source_frame(t) is not None for t in group.tick) for c in CAMERAS}
        for key, kind in lines.items():
            cam, line, direction = key
            n = coverage[cam]
            count = counts.get((bucket, *key), 0)
            route = routes.get(key)
            row = dict(**base, camera_id=cam, line_id=line, line_type=kind, direction=direction,
                       valid_ticks=n, complete=n == size, observed_crossings=count if n else None,
                       crossings=count if n == size else None, edge_id=route["edge_id"] if route else None)
            line_rows.append(row)
            if route:
                route_rows.append(dict(**row, from_zone=route["from_zone"], to_zone=route["to_zone"]))
    local = pd.DataFrame(line_rows).convert_dtypes()
    edges = pd.DataFrame(route_rows, columns=[*local.columns, "from_zone", "to_zone"]).convert_dtypes()
    return pd.DataFrame(zone_rows).convert_dtypes(), local, edges
