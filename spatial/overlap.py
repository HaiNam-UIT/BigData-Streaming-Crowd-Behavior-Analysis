"""Per-camera foot projections and geometric coverage on the Plaza grid."""

from itertools import combinations
import numpy as np
import yaml

from spatial.plaza import BOUNDS, CAMERAS, ROOT, Camera, load_config, on_grid


def inside(uv, polygon):
    """Vectorised Zone.contains, with the same boundary convention as GD1."""
    x, y = np.asarray(uv, float).reshape(-1, 2).T
    mask = np.zeros(len(x), dtype=bool)
    for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1]):
        hit = (y1 > y) != (y2 > y)
        mask[hit] ^= x[hit] < (x2-x1)*(y[hit]-y1)/(y2-y1+1e-12) + x1
    return mask


def coverage(cameras, polygons, step=.05):
    """Packed camera membership bits at cell centres, rows X ascending, columns Y ascending."""
    x0, x1, y0, y1 = BOUNDS
    if step not in (.025, .05, .1):
        raise ValueError("Use 2.5, 5 or 10 cm cells")
    x = np.arange(x0 + step/2, x1, step)
    y = np.arange(y0 + step/2, y1, step)
    shape = len(x), len(y)
    grid = np.stack(np.meshgrid(x, y, indexing="ij"), axis=-1).reshape(-1, 2)
    visible = np.zeros(len(grid), dtype=np.uint8)
    zones = np.zeros_like(visible)
    for idx, name in enumerate(CAMERAS):
        for start in range(0, len(grid), 30000):
            sl = slice(start, start + 30000)
            uv = cameras[name].to_image(grid[sl])
            visible[sl] |= np.isfinite(uv).all(axis=1).astype(np.uint8) << idx
            zones[sl] |= inside(uv, polygons[name]).astype(np.uint8) << idx
    return visible.reshape(shape), zones.reshape(shape)


def areas(masks, step):
    def area(mask):
        return round(np.count_nonzero(mask)*step**2, 6)

    counts = np.array([n.bit_count() for n in range(128)])[masks]
    by_cam = {cam: (masks & (1 << i)) != 0 for i, cam in enumerate(CAMERAS)}
    return dict(by_camera_m2={k: area(v) for k, v in by_cam.items()},
                pairs_m2={a+'-'+b: area(by_cam[a] & by_cam[b]) for a, b in combinations(CAMERAS, 2)},
                covered_m2=area(counts > 0), shared_m2=area(counts >= 2),
                multiplicity_m2={str(i): area(counts == i) for i in range(8)})


class PlazaMap:
    def __init__(self, step=.05):
        cfg = load_config()
        self.site = cfg["site_id"]
        self.session = cfg["session_id"]
        self.cameras = {k: Camera(v) for k, v in cfg["cameras"].items()}
        geometry = yaml.safe_load((ROOT / "configs/geometry.yaml").read_text(encoding="utf8"))
        self.polygons = {z["camera_id"]: z["polygon"] for z in geometry["zones"]}
        if (geometry["site_id"] != self.site or geometry["session_id"] != self.session
                or set(self.polygons) != set(CAMERAS) or len(geometry["zones"]) != len(CAMERAS)):
            raise ValueError("Unexpected Plaza geometry")
        self.step = step
        self.visible, self.zones = coverage(self.cameras, self.polygons, step)

    def project(self, name, uv):
        """Project one camera's N footpoints, excluding the source bit from zone peers."""
        xy = self.cameras[name].to_ground(uv)
        valid = on_grid(xy)
        own = inside(uv, self.polygons[name])
        peers = np.zeros(len(xy), dtype=np.uint8)
        use = own & valid
        ix, iy = np.floor((xy[use] - [BOUNDS[0], BOUNDS[2]]) / self.step).astype(int).T
        ix = np.minimum(ix, self.zones.shape[0]-1)
        iy = np.minimum(iy, self.zones.shape[1]-1)
        peers[use] = self.zones[ix, iy] & (127 ^ (1 << CAMERAS.index(name)))
        return xy, valid, own, peers

    def project_frame(self, frame):
        """Enrich one GD3 worker frame without mutating the upstream event or tracker IDs."""
        name = frame["camera_id"]
        if (frame["site_id"] != self.site or (frame["frame_width"], frame["frame_height"]) != self.cameras[name].size
                or frame["frame_status"] not in ("available", "missing")
                or (frame["frame_status"] == "missing" and frame["tracks"])):
            raise ValueError("Invalid projection input")
        tracks = frame["tracks"]
        xy, valid, own, peers = self.project(name, [t["bottom_center_xy"] for t in tracks])
        return {**frame, "tracks": [
            dict(t, ground_xy_m=pt.tolist() if ok else None, in_zone=bool(z),
                 zone_peers=[cam for i, cam in enumerate(CAMERAS) if bits & (1 << i)])
            for t, pt, ok, z, bits in zip(tracks, xy, valid, own, peers, strict=True)]}
