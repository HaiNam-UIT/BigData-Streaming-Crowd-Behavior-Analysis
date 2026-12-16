"""Conservative secondary-view recovery for the Plaza CAM02/CAM06 overlap."""
from dataclasses import dataclass

import numpy as np

from spatial.matching import match_pairs
from spatial.plaza import CAMERAS

SECONDARY = "CAM02"
PRIMARY = "CAM06"
PAIR = (1 << CAMERAS.index(SECONDARY)) | (1 << CAMERAS.index(PRIMARY))
LAG = 5  # ticks on the shared 10 Hz timeline


@dataclass(frozen=True)
class Recovery:
    # Ground-plane residual measured on the calibration split only.
    correction_m: tuple[float, float]
    clearance_m: float = .85
    history_m: float = 1.
    spacing_m: float = .70

    def __post_init__(self):
        if (np.shape(self.correction_m) != (2,) or not np.isfinite(self.correction_m).all()
                or np.linalg.norm(self.correction_m) > 1
                or not all(np.isfinite(v) and v > 0 for v in
                           (self.clearance_m, self.history_m, self.spacing_m))):
            raise ValueError("Invalid recovery parameters")

    @staticmethod
    def eligible(owner, xy):
        both = (owner.lookup(xy, coverage=True) & PAIR) == PAIR
        return both & owner.select(PRIMARY, xy)

    def additions(self, owner, points, kept, history, tick, *, paired=()):
        """Return extra CAM02 points only. Inputs are in-zone XY by camera at tick.

        history maps shared tick numbers to past in-zone CAM02 observations.
        A missing view must be omitted from points, never represented as empty.
        """
        if set(points) != set(CAMERAS) or tick - LAG not in history:
            return np.empty((0, 2))
        raw = points[SECONDARY]
        previous = history[tick - LAG]
        if not len(raw) or not len(previous):
            return np.empty((0, 2))
        eligible = self.eligible(owner, raw)
        if len(paired):
            eligible[list(paired)] = False
        source = raw[eligible]
        adjusted = source + self.correction_m
        selected = np.flatnonzero(self.eligible(owner, adjusted))
        if not len(selected):
            return np.empty((0, 2))
        kept_xy = np.concatenate([kept[c] for c in CAMERAS])
        accepted = []
        used = set()
        # Process isolated points first. One previous observation supports at most one addition.
        distances = np.linalg.norm(adjusted[selected, None] - kept_xy, axis=2).min(axis=1, initial=np.inf)
        for k in np.argsort(-distances, kind="stable"):
            if distances[k] < self.clearance_m:
                break
            i = selected[k]
            xy = adjusted[i]
            if any(np.linalg.norm(xy - other) < self.spacing_m for other in accepted):
                continue
            steps = np.linalg.norm(previous - source[i], axis=1)
            for j in np.argsort(steps, kind="stable"):
                if steps[j] > self.history_m:
                    break
                if j not in used:
                    accepted.append(xy)
                    used.add(j)
                    break
        return np.asarray(accepted, dtype=float).reshape(-1, 2)

    def refine(self, owner, points, kept):
        """Baseline preserves all original coordinates."""
        return set()

    def fuse(self, owner, points, history, tick):
        """Refine retained positions, then append unused secondary observations."""
        if set(points) != set(CAMERAS):
            raise ValueError("Need all seven views at the same tick")
        kept = {c: np.asarray(points[c][owner.select(c, points[c])], dtype=float) for c in CAMERAS}
        paired = self.refine(owner, points, kept)
        extra = self.additions(owner, points, kept, history, tick, paired=paired)
        return {**kept, SECONDARY: np.vstack((kept[SECONDARY], extra))}, extra


@dataclass(frozen=True)
class OverlapRecovery(Recovery):
    """Use CAM02 as spatial support before deciding whether to increase occupancy."""

    clearance_m: float = .70
    history_m: float = 1.20
    spacing_m: float = .55

    def refine(self, owner, points, kept):
        raw = points[SECONDARY]
        if not len(raw):
            return set()
        # A point already retained by CAM02 near its boundary may project into
        # the overlap after calibration. Move it once and preserve its source.
        existing = kept[SECONDARY]
        if len(existing):
            alt = existing + self.correction_m
            peers = np.concatenate([kept[c] for c in CAMERAS if c != SECONDARY])
            isolated = np.linalg.norm(alt[:, None] - peers, axis=2).min(axis=1, initial=np.inf) > .85
            enters = (owner.lookup(alt, coverage=True) & PAIR) == PAIR
            existing[isolated & enters] += .70 * np.asarray(self.correction_m)

        # In the three-view strip CAM01 has priority over CAM06. Use only
        # observations in the shared footprint, and never add in CAM01 cells.
        owners = owner.lookup(raw)
        shared = (owner.lookup(raw, coverage=True) & PAIR) == PAIR
        corrected = raw + self.correction_m
        paired = set()
        for camera in ("CAM01", PRIMARY):
            indices = np.flatnonzero(shared & (owners == CAMERAS.index(camera) + 1))
            if not len(indices) or not len(kept[camera]):
                continue
            peers = np.concatenate([kept[c] for c in CAMERAS if c != camera])
            for i, j, _ in match_pairs(corrected[indices], kept[camera], .80):
                k = indices[i]
                paired.add(k)
                current = kept[camera][j]
                proposal = current + .65 * (corrected[k] - current)
                if np.linalg.norm(peers - proposal, axis=1).min(initial=np.inf) > .65:
                    kept[camera][j] = proposal
        return paired
