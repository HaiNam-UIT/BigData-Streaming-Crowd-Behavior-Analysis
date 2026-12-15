"""GD4.2 checks on unseen markings and optional WILDTRACK location labels."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

from evaluation.check_plaza_calibration import check_landmarks, render_marks
from spatial.overlap import PlazaMap, areas, inside
from spatial.plaza import ROOT, CAMERAS, load_config

HOLDOUT = ROOT / "configs/plaza_holdout.json"


def held_out(previews=None):
    cfg = load_config()
    hold = json.loads(HOLDOUT.read_text(encoding="utf8"))
    if (hold["size"] != cfg["landmark_size"] or set(hold["landmarks"]) & set(cfg["landmarks"])
            or any(cfg[k] != hold[k] for k in ("site_id", "session_id"))):
        raise ValueError("Wrong landmark set")
    original = check_landmarks(cfg)["landmarks"]
    cfg["landmarks"] = hold["landmarks"]
    result = check_landmarks(cfg)
    separation = cdist([m["center_m"] for m in result["landmarks"].values()],
                       [m["center_m"] for m in original.values()]).min()
    if separation < .5:
        raise ValueError("Possible reused calibration point")
    if previews:
        render_marks(cfg, previews, hold["source_frames"])
    for cam in result["cameras"].values():
        del cam["ground_to_ideal_px"], cam["ideal_px_to_ground"], cam["center_m"]
    result["nearest_old_m"] = round(float(separation), 4)
    return result


def location(position):
    if not isinstance(position, int) or not 0 <= position < 480*1440:
        raise ValueError("Invalid positionID")
    return -3 + position % 480 * .025, -9 + position // 480 * .025


def match_pairs(actual, truth, radius):
    """Maximise matches within radius, then minimise total distance."""
    if not len(actual) or not len(truth):
        return []
    distances = cdist(actual, truth)
    cost = np.where(distances <= radius, distances, (1+min(distances.shape))*radius)
    i, j = linear_sum_assignment(cost)
    return [(int(a), int(b), float(distances[a, b])) for a, b in zip(i, j)
            if distances[a, b] <= radius]


def match_points(actual, truth, radius):
    return [distance for _, _, distance in match_pairs(actual, truth, radius)]


def compare(tracks, truth, ticks, radius, offset=0):
    errors = []
    predicted = annotated = 0
    for t in ticks:
        pts = tracks.get(t+offset, [])
        ref = truth[t]
        predicted += len(pts)
        annotated += len(ref)
        errors.extend(match_points(pts, ref, radius))
    n = len(errors)
    return dict(predicted=predicted, annotated=annotated, matched=n,
                precision=round(n/predicted, 4) if predicted else None,
                recall=round(n/annotated, 4) if annotated else None,
                median_m=round(float(np.median(errors)), 4) if n else None,
                p95_m=round(float(np.percentile(errors, 95)), 4) if n else None)


def annotated_locations(directory, world, tracks):
    # Compare the full set of zone positions at a tick. Never associate IDs across ticks.
    expected = {name: {} for name in CAMERAS}
    ticks = list(range(0, 2000, 5))
    for tick in ticks:
        records = json.loads((directory / f"{tick:08d}.json").read_text(encoding="utf8"))
        xy = np.array([location(r["positionID"]) for r in records]).reshape(-1, 2)
        for i, name in enumerate(CAMERAS):
            # View boxes in the reference frames are undistorted. Use the world label
            # and project it into the distorted local video before applying its zone.
            seen = np.array([any(v["viewNum"] == i and v["xmax"] > v["xmin"] and v["ymax"] > v["ymin"]
                                 for v in r["views"]) for r in records], dtype=bool)
            uv = world.cameras[name].to_image(xy)
            expected[name][tick] = xy[seen & inside(uv, world.polygons[name])]
    result = {}
    for name in CAMERAS:
        df = pd.read_parquet(tracks / f"{name}.parquet", filters=[("tick", "<=", 2005)])
        if not (df.camera_id.eq(name) & df.session_id.eq(world.session) & df.site_id.eq(world.site)).all():
            raise ValueError(f"Wrong input Parquet for {name}")
        groups = {t: g[["x_m", "y_m"]].to_numpy() for t, g in
                  df[df.zone_id.notna() & df.projection.eq("on_grid")].groupby("tick")}
        ref = expected[name]
        tests = {str(radius): compare(groups, ref, ticks, radius) for radius in (.5, 1.)}
        # Same 398 frames for all timing checks. Keep the producer timeline fixed.
        for key, subset in (("offset_matches_0.5m", ticks[2:]),
                            ("first_half_0.5m", ticks[2:201]), ("second_half_0.5m", ticks[201:])):
            tests[key] = {str(dt): compare(groups, ref, subset, .5, dt)["matched"]
                          for dt in range(-10, 11)}
        result[name] = tests
        print(name, tests["0.5"], tests["offset_matches_0.5m"], flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=ROOT/"artifacts/runs/gd42")
    parser.add_argument("--annotations", type=Path)
    parser.add_argument("--previews", type=Path)
    args = parser.parse_args()
    report = json.loads((args.run/"report.json").read_text(encoding="utf8"))
    report["holdout"] = held_out(args.previews)
    fine = PlazaMap(.025)
    for key, grid in (("zones", fine.zones), ("fov", fine.visible)):
        control = areas(grid, fine.step)
        report[key]["control_2.5cm"] = dict(shared_m2=control["shared_m2"], covered_m2=control["covered_m2"],
            max_pair_delta_m2=round(max(abs(value-report[key]["pairs_m2"][pair])
                                        for pair, value in control["pairs_m2"].items()), 5))
    if args.annotations:
        report["reference"] = annotated_locations(args.annotations, fine, args.run)
    (args.run/"checked.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf8")


if __name__ == "__main__":
    main()
