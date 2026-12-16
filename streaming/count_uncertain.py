"""Experimental count quality signal. One state per session and disjoint zone."""
from collections import deque
from math import isfinite
from statistics import mean, pstdev


class AlertDisplay:
    """Hold existing GD5.3 types for display only, without re-emitting them."""
    def __init__(self, clear_windows=2):
        self.clear_windows = clear_windows
        self.absent = {}

    def update(self, baseline, complete, uncertain):
        if complete:
            for kind in set(self.absent) | set(baseline):
                if kind in baseline:
                    self.absent[kind] = 0
                else:
                    self.absent[kind] += 1
                    if self.absent[kind] >= self.clear_windows:
                        del self.absent[kind]
        else:
            self.absent = dict.fromkeys(self.absent, 0)
        visible = set(self.absent)
        if uncertain:  # CountQuality already applies its own recovery period.
            visible.add("COUNT_UNCERTAIN")
        return "|".join(sorted(visible))


class CountQuality:
    def __init__(self, cfg):
        if not (0 < cfg["drop_fraction"] < 1 and cfg["min_reference_people"] > 0
                and cfg["max_reference_cv"] >= 0 and cfg["reference_windows"] >= 2
                and 1 <= cfg["required_votes"] <= cfg["vote_windows"] and cfg["clear_windows"] > 0):
            raise ValueError("Invalid count quality policy")
        self.cfg = cfg
        self.history = deque(maxlen=cfg["reference_windows"])
        self.votes = deque(maxlen=cfg["vote_windows"])
        self.active = False
        self.anchor = None
        self.streak = 0
        self.last = None

    def _gap(self):
        self.history.clear()
        self.votes.clear()
        self.streak = 0
        if not self.active:
            self.anchor = None

    def update(self, start, occupancy, *, complete=True, lost=0, peer_ticks=0):
        """Apply a 10 s observation. Vote only when the drop and evidence coincide."""
        if start < 0 or start % 100 or (self.last is not None and start <= self.last):
            raise ValueError("Expected ordered 10 s windows")
        if complete and (occupancy is None or not isfinite(occupancy) or occupancy < 0
                         or lost < 0 or not 0 <= peer_ticks <= 100):
            raise ValueError("Invalid count evidence")
        if self.last is not None and start != self.last + 100:
            self._gap()
        self.last = start
        if not complete:
            self._gap()
            return dict(status="NO_DATA", count=None, reference=self.anchor, drop=None,
                        candidate=False, votes=0, active=self.active, opened=False, closed=False,
                        delay_s=None, message="Không đủ dữ liệu")
        c = self.cfg
        if not self.active and not any(t is not None and start-t < 100*c["vote_windows"]
                                       for t in self.votes):
            self.anchor = None
        ref = self.anchor
        if ref is None and len(self.history) == self.history.maxlen:
            avg = mean(self.history)
            if avg >= c["min_reference_people"] and pstdev(self.history) <= c["max_reference_cv"] * avg:
                ref = avg
        drop = (ref - occupancy) / ref if ref else None
        low = ref is not None and occupancy <= ref * (1 - c["drop_fraction"])
        hit = low and (lost >= c["min_lost_tracks"] or peer_ticks >= c["peer_min_ticks"])
        if hit and self.anchor is None:
            self.anchor = ref
        self.votes.append(start if hit else None)
        hits = [t for t in self.votes if t is not None]
        opened = closed = False
        delay = None
        if not self.active and len(hits) >= c["required_votes"]:
            self.active = opened = True
            delay = (start - hits[0]) / 10
        if self.active:
            # Clear the suspicion after two complete negative windows, without
            # making any claim about whether the crowd has dispersed.
            unresolved = low if c.get("require_count_rebound", False) else hit
            self.streak = 0 if unresolved else self.streak + 1
            if self.streak >= c["clear_windows"]:
                self.active = False
                closed = True
                self.streak = 0
                self.votes.clear()
        if not self.active and (closed or not hits):
            self.anchor = None
        self.history.append(occupancy)
        status = "COUNT_UNCERTAIN" if self.active else "PENDING" if hits and not closed else "OBSERVED"
        return dict(status=status, count=occupancy, reference=ref, drop=drop, candidate=hit,
                    votes=len(hits), active=self.active, opened=opened, closed=closed, delay_s=delay,
                    message="Nghi đếm thiếu, cần xem lại" if self.active else
                            "Chờ xác nhận" if status == "PENDING" else "Có dữ liệu")
