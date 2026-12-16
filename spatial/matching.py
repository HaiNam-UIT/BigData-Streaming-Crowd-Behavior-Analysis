"""One-to-one matching of ground-plane observations in metres."""
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist


def match_pairs(actual, truth, radius):
    """Maximise matches within radius, then minimise total distance."""
    if not len(actual) or not len(truth):
        return []
    distances = cdist(actual, truth)
    cost = np.where(distances <= radius, distances, (1+min(distances.shape))*radius)
    i, j = linear_sum_assignment(cost)
    return [(int(a), int(b), float(distances[a, b])) for a, b in zip(i, j)
            if distances[a, b] <= radius]
