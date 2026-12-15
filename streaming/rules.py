"""GD5.3. One state per camera/zone/session. Consume finalized 10 s windows in order."""
from collections import deque
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
import math

import numpy as np


@dataclass(frozen=True)
class Window:
    start: int
    occupancy: float
    forward: int
    reverse: int
    # Fixed world grid centres -> number of ticks with enough neighbours.
    clusters: dict
    valid_ticks: int = 100
    line_ticks: int = 100


def cluster_ticks(ticks, xy, cfg):
    """Count distinct ticks per fixed disk, including disks crossing grid boundaries."""
    step = cfg["grid_m"]
    reach = math.ceil(cfg["radius_m"] / step)
    offsets = np.arange(-reach, reach + 1)
    grid = np.stack(np.meshgrid(offsets, offsets), axis=-1).reshape(-1, 2)
    # Nearest world grid point plus all neighbours in the search radius.
    centers = (np.rint(xy / step).astype(int)[:, None, :] + grid) * step
    near = np.sum((centers - xy[:, None, :])**2, axis=2) <= cfg["radius_m"]**2
    triples = np.column_stack([np.broadcast_to(ticks[:, None], near.shape)[near], centers[near]])
    unique, counts = np.unique(triples, axis=0, return_counts=True)
    hits = unique[counts >= cfg["min_people"], 1:]
    centers, duration = np.unique(hits, axis=0, return_counts=True)
    return {tuple(map(float, c)): int(n) for c, n in zip(centers, duration) if n >= cfg["min_ticks"]}


def select_centers(strength, radius):
    """Choose distinct disks. Prefer a separated pair to a single bridging disk."""
    ranked = sorted(strength, key=lambda k: (-strength[k], k))
    def far(a, b):
        return math.dist(a, b) > 2*radius

    pairs = [(a, b) for i, a in enumerate(ranked) for b in ranked[i+1:] if far(a, b)]
    if not pairs:
        return ranked[:1]
    chosen = list(max(pairs, key=lambda p: sum(strength[c] for c in p)))
    for center in ranked:
        if all(far(center, other) for other in chosen):
            chosen.append(center)
    return sorted(chosen)


class RuleState:
    def __init__(self, config, clock, site, session, camera, zone, line, area):
        self.cfg, self.clock = config, clock
        self.site, self.session, self.camera = site, session, camera
        self.zone, self.line, self.area = zone, line, area
        if clock.fps != 10 or area <= 0 or not math.isfinite(area):
            raise ValueError("Expected Plaza 10 fps and a positive zone area")
        group, flow = config["gathering"], config["counterflow"]
        if (config["history_bins"] < 1 or group["consecutive_bins"] < 2
                or not 0 < group["min_ticks"] <= 100 or group["min_people"] < 2
                or min(group["grid_m"], group["radius_m"]) <= 0
                or not 0.5 < flow["dominant_share"] <= 1
                or min(flow["min_history_crossings"], flow["min_opposite"]) < 1
                or config["density_spike"]["min_ratio"] < 1
                or min(config["density_spike"].values()) <= 0):
            raise ValueError("Invalid alert thresholds")
        self.history = deque(maxlen=config["history_bins"])
        self.flow_history = deque(maxlen=config["history_bins"])
        self.clusters = deque(maxlen=config["gathering"]["consecutive_bins"])
        self.groups = {}
        self.previous_centers = set()
        self.last_gap = None
        self.policy = config.get("replay")
        if self.policy:
            policy = self.policy
            if (not 0 <= policy["max_missing_ticks"] < 100
                    or not 0 <= policy["allowed_lateness_ticks"] < 100
                    or not 0 < policy["group_match_m"] <= group["radius_m"]
                    or policy["group_grace_bins"] < 0):
                raise ValueError("Invalid replay thresholds")
        self.active = set()
        self.last = None

    def update(self, start, window):
        """Process finalized bins. Missing bins never count as evidence."""
        if start < 0 or start % 100 or (self.last is not None and start <= self.last):
            raise ValueError("Duplicate, off-grid or out-of-order window")
        if window is not None and (window.start != start or start+100 > self.clock.ticks
                                   or not all(map(math.isfinite, (window.occupancy, window.forward, window.reverse)))
                                   or min(window.occupancy, window.forward, window.reverse) < 0
                                   or not 0 <= window.valid_ticks <= 100 or not 0 <= window.line_ticks <= 100):
            raise ValueError("Invalid observation")
        if window is None or (self.last is not None and start != self.last + 100):
            self.history.clear()
            self.flow_history.clear()
            self.clusters.clear()
            self.active.clear()
            if not self.policy or self.last is None or start-self.last > 100:
                self.groups.clear()
        self.last = start
        if window is None:
            self.last_gap = start
            self.previous_centers.clear()
            return []
        minimum = 100 - self.policy["max_missing_ticks"] if self.policy else 100
        spatial_ok = window.valid_ticks >= minimum
        flow_ok = window.line_ticks >= minimum
        if spatial_ok:
            self.clusters.append(window.clusters)
        else:
            self.last_gap = start
            self.previous_centers.clear()
            self.clusters.clear()
            self.history.clear()
        if not flow_ok:
            self.flow_history.clear()
        hits = {}
        groups = []
        if len(self.clusters) == self.clusters.maxlen:
            shared = set.intersection(*({k for k, v in c.items() if v >= self.cfg["gathering"]["min_ticks"]}
                                       for c in self.clusters))
            if self.policy:
                groups = self._groups(start, shared)
            elif shared:
                center = max(sorted(shared), key=lambda k: min(c[k] for c in self.clusters))
                hits["POSSIBLE_GATHERING"] = dict(
                    metric="min_cluster_ticks_per_window", value=min(c[center] for c in self.clusters),
                    threshold=self.cfg["gathering"]["min_ticks"], center_m=list(center),
                    min_people=self.cfg["gathering"]["min_people"], radius_m=self.cfg["gathering"]["radius_m"],
                    windows_persisted=len(self.clusters), context_start_tick=start+100-100*len(self.clusters))
        if len(self.history) == self.history.maxlen:
            self._density(window, hits)
        if len(self.flow_history) == self.flow_history.maxlen:
            self._flow(window, hits)
        if spatial_ok:
            self.history.append(window)
        if flow_ok:
            self.flow_history.append(window)
        alerts = [self._event(kind, start+100, data) for kind, data in hits.items() if kind not in self.active]
        self.active = set(hits)
        if groups:
            self.active.add("POSSIBLE_GATHERING")
        return alerts + [event for event in groups if event is not None]

    def _groups(self, start, shared):
        cfg = self.cfg["gathering"]
        strength = {k: min(c[k] for c in self.clusters) for k in shared}
        centers = select_centers(strength, cfg["radius_m"])
        expiry = 100 * (1 + self.policy["group_grace_bins"])
        if self.last_gap is not None and start-self.last_gap <= 100*len(self.clusters):
            expiry += 100 * (len(self.clusters)-1)
        tracks = {k: v for k, v in self.groups.items() if start-v[1] <= expiry}
        distances = sorted((math.dist(center, old), center, key)
                           for center in centers for key, (old, _) in tracks.items())
        matched = {}
        # The strongest grid point can switch sides of a stationary group. Require
        # support at a common intermediate point in both bins for a wider match.
        bridge = self.previous_centers & shared
        self.previous_centers = shared
        limit = self.policy["group_match_m"]
        for distance, center, key in distances:
            if center in matched or key in matched.values():
                continue
            old, last = tracks[key]
            if distance <= limit or (start-last == 100 and any(
                    math.dist(old, p) <= limit and math.dist(p, center) <= limit for p in bridge)):
                matched[center] = key
        result = []
        for center in centers:
            key = matched.get(center)
            event = None
            if key is None:
                key = f"{self.camera}-{start}-{center[0]}-{center[1]}"
                event = self._event("POSSIBLE_GATHERING", start+100, dict(
                    group_id=key, center_m=list(center), metric="min_cluster_ticks_per_window",
                    value=strength[center], threshold=cfg["min_ticks"], min_people=cfg["min_people"],
                    radius_m=cfg["radius_m"], windows_persisted=len(self.clusters),
                    context_start_tick=start+100-100*len(self.clusters)))
            tracks[key] = (center, start)
            result.append(event)
        self.groups = tracks
        return result

    def _density(self, window, hits):
        cfg = self.cfg["density_spike"]
        baseline = sum(h.occupancy for h in self.history) / len(self.history)
        threshold = max(cfg["min_gain_per_m2"], cfg["min_gain_people"]/self.area,
                        (cfg["min_ratio"]-1)*baseline/self.area)
        delta = (window.occupancy-baseline)/self.area
        if delta >= threshold:
            hits["DENSITY_SPIKE"] = dict(metric="density_gain_m2", value=delta, threshold=threshold,
                                         area_m2=self.area, previous_mean=baseline, current=window.occupancy,
                                         context_start_tick=self.history[0].start)

    def _flow(self, window, hits):
        cfg = self.cfg["counterflow"]
        f = sum(h.forward for h in self.flow_history)
        r = sum(h.reverse for h in self.flow_history)
        if f+r < cfg["min_history_crossings"] or max(f, r)/(f+r) < cfg["dominant_share"]:
            return
        opposite, same = ((window.reverse, window.forward) if f > r else (window.forward, window.reverse))
        if opposite >= cfg["min_opposite"] and opposite > same:
            hits["POSSIBLE_COUNTERFLOW"] = dict(
                metric="opposite_confirmations", value=opposite, threshold=max(same+1, cfg["min_opposite"]),
                line_id=self.line, reference="FORWARD" if f > r else "REVERSE",
                history_forward=f, history_reverse=r, same=same, context_start_tick=self.flow_history[0].start)

    def _event(self, kind, tick, evidence):
        key = f"{self.site}/{self.session}/{self.camera}/{self.zone}/{kind}/{tick}"
        if self.policy:
            evidence["window_end_tick"] = tick
            if "group_id" in evidence:
                key += "/" + evidence["group_id"]
            if kind == "POSSIBLE_COUNTERFLOW":
                evidence["metric"] = "opposite_crossings"
                tick += self.policy["allowed_lateness_ticks"]
        timestamp = self.clock.epoch + timedelta(seconds=tick/self.clock.fps)
        return dict(alert_id=sha256(key.encode()).hexdigest(), site_id=self.site, zone_id=self.zone,
                    timestamp=timestamp.isoformat(), alert_type=kind, severity="info",
                    rule_id={"DENSITY_SPIKE": "density_spike", "POSSIBLE_GATHERING": "gathering",
                             "POSSIBLE_COUNTERFLOW": "counterflow"}[kind],
                    evidence=dict(camera_id=self.camera, session_id=self.session, emitted_tick=tick, **evidence))
