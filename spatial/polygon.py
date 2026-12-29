"""Shared point-in-polygon rule for finite image coordinates in pixels."""

# Only absorb floating-point roundoff, not the visible width of a drawn line.
_EPS_PX = 1e-9


def covers_xy(x, y, polygon):
    """Include edges and vertices. x and y may be floats or NumPy arrays."""
    inside = boundary = False
    x1, y1 = polygon[-1]
    for x2, y2 in polygon:
        dx, dy = x2 - x1, y2 - y1
        cross = dx * (y - y1) - dy * (x - x1)
        # The supporting line extends beyond the segment. Bound both axes,
        # including for horizontal edges and repeated vertices.
        boundary |= (
            (abs(cross) <= _EPS_PX * max(abs(dx), abs(dy)))
            & (x >= min(x1, x2) - _EPS_PX) & (x <= max(x1, x2) + _EPS_PX)
            & (y >= min(y1, y2) - _EPS_PX) & (y <= max(y1, y2) + _EPS_PX)
        )
        # Half-open ray crossings count a shared vertex only once.
        inside ^= ((y1 > y) != (y2 > y)) & ((cross > 0) == (dy > 0))
        x1, y1 = x2, y2
    return inside | boundary
