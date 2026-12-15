"""Conservative secondary-view recovery for the Plaza CAM02/CAM06 overlap."""
from dataclasses import dataclass

import numpy as np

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

    def additions(self, owner, points, kept, history, tick):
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
        source = raw[self.eligible(owner, raw)]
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

    def fuse(self, owner, points, history, tick):
        """Keep the original primary assignments intact and append by source camera."""
        if set(points) != set(CAMERAS):
            raise ValueError("Need all seven views at the same tick")
        kept = {c: points[c][owner.select(c, points[c])] for c in CAMERAS}
        extra = self.additions(owner, points, kept, history, tick)
        return {**kept, SECONDARY: np.vstack((kept[SECONDARY], extra))}, extra
