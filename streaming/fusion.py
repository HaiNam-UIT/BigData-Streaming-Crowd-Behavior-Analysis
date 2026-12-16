"""Fuse matched camera footpoints and maintain short-lived ground track IDs."""

from dataclasses import dataclass
from math import dist


MAX_CAMERA_DISTANCE_M = 0.75
CAMERA_AMBIGUITY_MARGIN_M = 0.12
MAX_CAMERA_SKEW_MS = 50
MAX_TRACK_DISTANCE_M = 0.75
TRACK_TIMEOUT_MS = 800

Point = tuple[float, float]


@dataclass(frozen=True)
class Observation:
    position: Point
    source: str


@dataclass(frozen=True)
class Track:
    position: Point
    last_seen_ms: int


def mutual_matches(
    left: list[Point], right: list[Point], radius_m: float, margin_m: float = 0.0
) -> dict[int, int]:
    """Accept pairs that are each other's closest unambiguous candidate."""
    if not left or not right:
        return {}

    def nearest(points: list[Point], candidates: list[Point]) -> dict[int, int]:
        matches = {}
        for index, point in enumerate(points):
            distances = sorted((dist(point, candidate), i) for i, candidate in enumerate(candidates))
            distance, candidate = distances[0]
            ambiguous = len(distances) > 1 and distances[1][0] - distance < margin_m
            if distance <= radius_m and not ambiguous:
                matches[index] = candidate
        return matches

    forward = nearest(left, right)
    reverse = nearest(right, left)
    return {i: j for i, j in forward.items() if reverse.get(j) == i}


def merge_views(cam01: list[Point], cam03: list[Point], skew_ms: int | None) -> list[Observation]:
    matches = {}
    if skew_ms is not None and skew_ms <= MAX_CAMERA_SKEW_MS:
        matches = mutual_matches(cam01, cam03, MAX_CAMERA_DISTANCE_M, CAMERA_AMBIGUITY_MARGIN_M)

    observations = []
    for i, (x, y) in enumerate(cam01):
        if i in matches:
            x_other, y_other = cam03[matches[i]]
            observations.append(Observation(((x + x_other) / 2, (y + y_other) / 2), "Both cameras"))
        else:
            observations.append(Observation((x, y), "CAM01"))
    matched_cam03 = set(matches.values())
    observations.extend(
        Observation(point, "CAM03") for i, point in enumerate(cam03) if i not in matched_cam03
    )
    return observations


def pair_observations(pair: dict, bounds: dict[str, list[float]]) -> list[Observation] | None:
    cam01 = pair["cam01_ground_points"]
    cam03 = pair["cam03_ground_points"]
    if cam01 is None and cam03 is None:
        return None

    x_min, x_max = bounds["x_m"]
    y_min, y_max = bounds["y_m"]

    def inside_region(points: list[dict] | None) -> list[Point]:
        return [
            (point["x_m"], point["y_m"])
            for point in (points or [])
            if x_min <= point["x_m"] <= x_max and y_min <= point["y_m"] <= y_max
        ]

    return merge_views(inside_region(cam01), inside_region(cam03), pair["skew_ms"])


def assign_tracks(
    observations: list[Observation], tracks: dict[int, Track], next_id: int, timestamp_ms: int
) -> tuple[list[dict], dict[int, Track], int]:
    # A fixed ordering also gives the same tie-breaking after checkpoint recovery.
    track_ids = sorted(tracks)
    matches = mutual_matches(
        [observation.position for observation in observations],
        [tracks[track_id].position for track_id in track_ids],
        MAX_TRACK_DISTANCE_M,
    )

    people = []
    updates = {}
    for index, observation in enumerate(observations):
        if index in matches:
            track_id = track_ids[matches[index]]
        else:
            track_id = next_id
            next_id += 1
        updates[track_id] = Track(observation.position, timestamp_ms)
        x_m, y_m = observation.position
        people.append({"track_id": track_id, "x_m": x_m, "y_m": y_m, "source": observation.source})
    return people, updates, next_id
