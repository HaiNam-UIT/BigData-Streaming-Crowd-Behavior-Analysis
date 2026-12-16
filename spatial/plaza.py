"""WILDTRACK pinhole calibration for the original (distorted) Plaza video."""

import json
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs/plaza_calibration.json"
CAMERAS = tuple(f"CAM{i:02d}" for i in range(1, 8))
# WILDTRACK X-first lattice, metres. A point outside this area is not a grid cell.
BOUNDS = (-3., 9., -9., 27.)


def load_config():
    cfg = json.loads(CONFIG.read_text(encoding="utf8"))
    if (set(cfg["cameras"]) != set(CAMERAS) or cfg["source_size"] != [1920, 1080]
            or cfg["landmark_size"] != [960, 540]):
        raise ValueError("Unexpected Plaza calibration")
    return cfg


class Camera:
    """Image coordinates are continuous pixel coordinates measured from the top left."""

    def __init__(self, params, size=(960, 540)):
        if tuple(size) not in ((960, 540), (1920, 1080)):
            raise ValueError("Only uncropped Plaza frames at 960x540 or 1920x1080 are supported")
        self.size = tuple(size)
        scale = size[0] / 1920
        self.K = np.diag([scale, scale, 1.]) @ np.asarray(params["K"], dtype=float)
        self.dist = np.asarray(params["dist"], dtype=float).reshape(5)
        self.rvec = np.asarray(params["rvec"], dtype=float).reshape(3)
        self.R = cv2.Rodrigues(self.rvec)[0]
        self.t = np.asarray(params["t_cm"], dtype=float).reshape(3) / 100
        self.center = -self.R.T @ self.t
        # For Z=0 the third rotation column disappears. Keep the physical scale
        # so that the inverse homogeneous denominator is the reciprocal depth.
        self.H = self.K @ np.column_stack((self.R[:, :2], self.t))
        if (not np.all(np.isfinite(self.H)) or not np.all(np.isfinite(self.dist))
                or self.center[2] <= 0 or np.linalg.cond(self.H) > 1e10):
            raise ValueError("Invalid camera calibration")
        self.inverse = np.linalg.inv(self.H)

    def undistort(self, uv):
        pts = np.asarray(uv, dtype=float).reshape(-1, 1, 2)
        if not len(pts):
            return np.empty((0, 2))
        iterate = getattr(cv2, "undistortPointsIter", cv2.undistortPoints)
        return iterate(pts, self.K, self.dist, None, None, self.K, (3, 100, 1e-8))[:, 0]

    def _project(self, xy):
        xyz = np.column_stack((xy, np.zeros(len(xy))))
        return cv2.projectPoints(xyz, self.rvec, self.t, self.K, self.dist)[0][:, 0]

    def _inside(self, uv):
        return ((uv >= 0) & (uv < self.size)).all(axis=1)

    def to_ground(self, uv):
        """Return N×2 metres. Invalid, sky or unstable inverse pixels yield NaN pairs."""
        uv = np.asarray(uv, dtype=float).reshape(-1, 2)
        out = np.full_like(uv, np.nan)
        idx = np.flatnonzero(self._inside(uv))
        ideal = self.undistort(uv[idx])
        rays = np.column_stack((ideal, np.ones(len(idx)))) @ self.inverse.T
        ok = np.isfinite(rays).all(axis=1) & (rays[:, 2] > 1e-8)
        xy = rays[ok, :2] / rays[ok, 2:]
        if len(xy):
            error = np.linalg.norm(self._project(xy) - uv[idx[ok]], axis=1)
            valid = error <= 0.05
            out[idx[ok][valid]] = xy[valid]
        return out

    def to_image(self, xy):
        """Reproject metres onto the video. Reject points behind/outside or folded by distortion."""
        xy = np.asarray(xy, dtype=float).reshape(-1, 2)
        uv = np.full_like(xy, np.nan)
        idx = np.flatnonzero(np.isfinite(xy).all(axis=1) & (xy @ self.R[2, :2] + self.t[2] > 1e-8))
        if len(idx):
            candidate = self._project(xy[idx])
            ok = np.linalg.norm(self.to_ground(candidate) - xy[idx], axis=1) < 1e-3
            uv[idx[ok]] = candidate[ok]
        return uv


def on_grid(xy):
    x0, x1, y0, y1 = BOUNDS
    x, y = np.asarray(xy, dtype=float).reshape(-1, 2).T
    return (x >= x0) & (x < x1) & (y >= y0) & (y < y1)
