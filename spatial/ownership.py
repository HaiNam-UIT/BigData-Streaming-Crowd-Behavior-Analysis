"""Fixed, exclusive camera assignment on the Plaza floor grid."""
import numpy as np

from spatial.plaza import BOUNDS, CAMERAS, on_grid


class Ownership:
    """Zero means uncovered. Codes 1..7 correspond to CAM01..CAM07."""

    def __init__(self, world, priority):
        self.priority = tuple(priority)
        if sorted(self.priority) != list(CAMERAS):
            raise ValueError("Expected each camera exactly once")
        self.step = world.step
        self.coverage = world.zones.copy()
        self.grid = np.zeros_like(world.zones, dtype=np.uint8)
        for name in reversed(self.priority):
            index = CAMERAS.index(name)
            self.grid[(world.zones & (1 << index)) != 0] = index + 1

    def lookup(self, xy, *, coverage=False):
        pts = np.asarray(xy, float).reshape(-1, 2)
        valid = on_grid(pts)
        owner = np.zeros(len(pts), dtype=np.uint8)
        cells = np.floor((pts[valid] - [BOUNDS[0], BOUNDS[2]]) / self.step).astype(int)
        i, j = np.minimum(cells, np.array(self.grid.shape) - 1).T
        grid = self.coverage if coverage else self.grid
        owner[valid] = grid[i, j]
        return owner

    def select(self, camera, xy):
        """Input must already be filtered by the source polygon."""
        return self.lookup(xy) == CAMERAS.index(camera) + 1
