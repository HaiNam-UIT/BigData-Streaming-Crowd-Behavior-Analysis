"""GD4.3 coverage and count audit. Fit on the first 100 seconds only."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from evaluation.check_ground import location, match_pairs
from evaluation.plaza_footpoints import OUT, TICKS
from spatial.overlap import PlazaMap, inside
from spatial.ownership import Ownership
from spatial.plaza import CAMERAS, ROOT


def reference(world, directory, tick):
    rows = json.loads((directory / f"{tick:08d}.json").read_bytes())
    if len({r["personID"] for r in rows}) != len(rows):
        raise ValueError(f"Repeated person at {tick}")
    xy = np.array([location(r["positionID"]) for r in rows]).reshape(-1, 2)
    visible = {}
    for i, name in enumerate(CAMERAS):
        seen = np.array([any(v["viewNum"] == i and v["xmax"] > v["xmin"] and v["ymax"] > v["ymin"]
                             for v in r["views"]) for r in rows], dtype=bool)
        uv = world.cameras[name].to_image(xy)
        visible[name] = seen & inside(uv, world.polygons[name])
    return xy, visible


def project(world, name, feet):
    points, valid, own, _ = world.project(name, feet)
    return points[valid & own]


def totals(n, predicted, matched):
    return dict(reference=n, predicted=predicted, matched=matched,
                precision=round(matched / predicted, 5) if predicted else None,
                recall=round(matched / n, 5) if n else None,
                f1=round(2 * matched / (predicted + n), 5) if predicted + n else 0.)


def fit(samples):
    scores = {}
    for cam in CAMERAS:
        count = predicted = hits = 0
        for truth, seen, pts in samples:
            ref = truth[seen[cam]]
            count += len(ref)
            predicted += len(pts[cam])
            hits += len(match_pairs(pts[cam], ref, .5))
        scores[cam] = totals(count, predicted, hits)
    return sorted(CAMERAS, key=lambda c: (-scores[c]["f1"], c)), scores


def score(samples, owner=None, radius=.5):
    n = predicted = hits = duplicates = error = 0
    for truth, seen, pts in samples:
        ref = truth[np.logical_or.reduce(list(seen.values()))]
        groups = [pts[c] if owner is None else pts[c][owner.select(c, pts[c])] for c in CAMERAS]
        merged = np.concatenate(groups)
        n += len(ref)
        predicted += len(merged)
        hits += len(match_pairs(merged, ref, radius))
        error += abs(len(merged) - len(ref))
        # One independent assignment per view. Count additional views per reference row.
        ids = [j for g in groups for _, j, _ in match_pairs(g, ref, radius)]
        duplicates += len(ids) - len(set(ids))
    return dict(**totals(n, predicted, hits), extra_views=duplicates,
                ticks=len(samples), count_mae=round(error / len(samples), 4))


def shared_labels(samples, a, b):
    """Same WILDTRACK row visible in both polygons at one instant."""
    counts = [int((seen[a] & seen[b]).sum()) for _, seen, _ in samples]
    return dict(shared=sum(counts), ticks_with_shared=sum(n > 0 for n in counts),
                peak=max(counts))


def timing_checks(samples, world, directory):
    # Do not apply these offsets to the producer. Compare fixed, disjoint time blocks.
    results = {}
    for c in ("CAM02", "CAM06"):
        df = pd.read_parquet(directory / f"{c}.parquet", filters=[("tick", "<=", 2005)])
        if not (df.camera_id.eq(c) & df.session_id.eq(world.session) & df.site_id.eq(world.site)).all():
            raise ValueError(c)
        tracks = {t: g[["x_m", "y_m"]].to_numpy() for t, g in
                  df[df.zone_id.notna() & df.projection.eq("on_grid")].groupby("tick")}
        results[c] = []
        for start in range(0, 2000, 500):
            ticks = [t for t in TICKS if start <= t < start + 500 and t >= 10]
            refs = {t: samples[t // 5][0][samples[t // 5][1][c]] for t in ticks}
            scores = {dt: sum(len(match_pairs(tracks.get(t + dt, []), ref, .5))
                              for t, ref in refs.items()) for dt in range(-10, 11)}
            results[c].append(dict(start=start, ticks=len(ticks), nominal=scores[0],
                                   best=max(scores.values()),
                                   offsets=[dt for dt, n in scores.items() if n == max(scores.values())]))
    return results


def session_counts(owner, world, directory):
    meta = json.loads((directory / "report.json").read_bytes())
    size = meta["ticks"]
    counts = pd.DataFrame({"tick": np.arange(size)})
    complete = np.ones(size, dtype=bool)
    for c in CAMERAS:
        info = meta["cameras"][c]
        df = pd.read_parquet(directory / f"{c}.parquet",
                             columns=["tick", "camera_id", "session_id", "site_id", "x_m", "y_m",
                                      "projection", "zone_id"])
        if not (df.camera_id.eq(c) & df.session_id.eq(world.session) & df.site_id.eq(world.site)
                & df.tick.between(0, size - 1)).all():
            raise ValueError(f"Invalid GD4.2 input for {c}")
        df = df[df.zone_id.notna() & df.projection.eq("on_grid")]
        if len(df) != info["zone_on_grid"]:
            raise ValueError(f"Incomplete input for {c}")
        keep = owner.select(c, df[["x_m", "y_m"]].to_numpy())
        missing = info["missing_ticks"]
        counts[c] = pd.array(np.bincount(df.tick[keep], minlength=size), dtype="Int64")
        counts.loc[missing, c] = pd.NA
        if np.any(owner.grid == CAMERAS.index(c) + 1):
            complete[missing] = False
    counts["complete"] = complete
    counts["total"] = counts[list(CAMERAS)].sum(axis=1).where(complete).astype("Int64")
    counts.to_parquet(OUT / "gd42_counts.parquet", index=False)
    return dict(ticks=size, incomplete_ticks=np.where(~complete)[0].tolist(),
                retained={c: int(counts[c].sum()) for c in CAMERAS},
                complete_total=int(counts.total.sum()))


def worker_counts(world, owner, path):
    seen = set()
    initial = retained = 0
    with path.open(encoding="utf8") as stream:
        for line in stream:
            f = json.loads(line)
            name = f["camera_id"]
            key = f["tick"], name
            if (key in seen or f["frame_status"] != "available" or f["site_id"] != world.site
                    or (f["frame_width"], f["frame_height"]) != world.cameras[name].size):
                raise ValueError(key)
            seen.add(key)
            pts = project(world, name, [t["bottom_center_xy"] for t in f["tracks"]])
            initial += len(pts)
            retained += int(owner.select(name, pts).sum())
    if seen != {(t, c) for t in range(4670, 4910) for c in CAMERAS}:
        raise ValueError("Expected the full GD3 benchmark window")
    return dict(session=path.parents[1].name, frames=len(seen), initial=initial, retained=retained)


def render(grid, path):
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch
    from spatial.plaza import BOUNDS

    colors = ["#edf1f4", "#215398", "#b94832", "#8d66b8", "#2e8075",
              "#e4b13b", "#739447", "#388aba"]
    fig, ax = plt.subplots(figsize=(12, 5), layout="constrained")
    x0, x1, y0, y1 = BOUNDS
    ax.imshow(grid, origin="lower", extent=(y0, y1, x0, x1), interpolation="nearest",
              vmin=0, vmax=7, cmap=ListedColormap(colors))
    ax.set(title="Plaza · Camera phụ trách từng ô mặt sân", xlabel="Y (m)", ylabel="X (m)")
    ax.legend(handles=[Patch(color=colors[i + 1], label=c) for i, c in enumerate(CAMERAS)],
              ncol=7, loc="upper center", bbox_to_anchor=(.5, -.14), frameon=False)
    fig.savefig(path, dpi=145)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--annotations", type=Path, default=ROOT / "artifacts/runs/gd41/annotations_positions")
    parser.add_argument("--gd42", type=Path)
    parser.add_argument("--map", type=Path)
    parser.add_argument("--worker", type=Path, nargs="+")
    args = parser.parse_args()
    world = PlazaMap()
    raw = json.loads((OUT / "feet.json").read_bytes())
    cams = raw.pop("cameras")
    samples = [(*reference(world, args.annotations, t),
                {c: project(world, c, cams[c][str(t)]) for c in CAMERAS}) for t in TICKS]
    priority, training = fit(samples[:200])
    owner = Ownership(world, priority)
    areas = {c: round(np.count_nonzero(owner.grid == i+1) * world.step**2, 5)
             for i, c in enumerate(CAMERAS)}
    result = dict(**raw, step_m=world.step, priority=priority, fit=training, area_m2=areas,
                  evaluation={str(r): dict(before=score(samples[200:], None, r),
                                           after=score(samples[200:], owner, r)) for r in (.5, 1.)})
    result["shared_reference_test"] = {a+"-"+b: shared_labels(samples[200:], a, b)
                                       for a, b in (("CAM01", "CAM03"), ("CAM02", "CAM06"))}
    if args.gd42:
        result["gd42"] = session_counts(owner, world, args.gd42)
        result["gd42_timing"] = timing_checks(samples, world, args.gd42)
    if args.worker:
        result["stream_replay"] = [worker_counts(world, owner, p) for p in args.worker]
    np.save(OUT / "owner.npy", owner.grid)
    if args.map:
        render(owner.grid, args.map)
    (OUT / "report.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf8")
    print(priority, areas, result["evaluation"], flush=True)


if __name__ == "__main__":
    main()
