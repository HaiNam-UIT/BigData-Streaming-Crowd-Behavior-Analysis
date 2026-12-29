"""Optional CAM07 group recovery on the existing Plaza F detail view.

The base stream and the F acceptance history remain independent. Only emit
when a confirmed companion, a short crossing and a unique occluded crossing
can all be distinguished in the same crop. No extra detector invocation.
"""
from collections import Counter
from dataclasses import replace

from evaluation import task27_crossing as base
from evaluation import task27_occlusion as occ
from workers.plaza_e import Hit, MAX_LAG, POLICY, TARGET
from workers.plaza_focus import BIN, DetailFlow


class GroupFlow(DetailFlow):
    def __init__(self, lines):
        super().__init__(lines)
        self.short = []
        self.recovered = []
        self.group_stats = Counter()
        self.group_decisions = []

    def evidence(self, h):
        status = super().evidence(h)
        if status == "short" and h.mode == "D" and self.visible_crossing(h):
            self.short.append(h)
        return status

    def visible_crossing(self, h):
        # The original counter required a real side change and dwell. A new
        # ID must also move smoothly through the line and then persist.
        rows = [r for r in self.crop.tracks[h.track] if abs(r[0] - h.raw) <= 9]
        times = {r[0] for r in rows}
        if not {h.raw - 2, h.raw - 1, h.raw}.issubset(times):
            return False
        if sum(t >= h.raw for t in times) < 5 or sum(r[2] >= self.lower for r in rows) < 2:
            return False
        fit = occ.model(rows, self.crop.target)
        if not fit or abs(fit[1] - h.raw) > 2 or fit[2] > .05 * fit[4]:
            return False
        # Check that the apparently clipped feet actually overlap a closer box.
        hidden = {t: (x, y) for t, x, y, *_ in rows
                  if abs(t - h.raw) <= 4 and y < self.lower}
        covered = set()
        for key, group in self.crop.tracks.items():
            if key == h.track:
                continue
            for t, x, y, top, width, _ in group:
                if t in hidden:
                    cx, foot = hidden[t]
                    if abs(cx - x) <= width / 2 and top <= foot <= y - 4:
                        covered.add(t)
        return len(covered) >= 2

    def bridges(self, h, companion, t):
        tracks = self.crop.tracks
        line = self.crop.target
        spans = list(occ.pieces(tracks, POLICY.gap))
        index = occ.frame_index(tracks)
        witnesses = (h.track, companion.track)
        for tid, first in spans:
            last = first[-1][0]
            if tid in witnesses or abs(last - h.frame) > BIN:
                continue
            left = [r for r in first if last - r[0] < 15]
            a = occ.model(left, line)
            if not a:
                continue
            for other, second in spans:
                raw = second[0][0]
                if other in witnesses or tid == other or not 1 <= raw - last - 1 <= POLICY.gap:
                    continue
                if raw + 14 > t or abs(raw - h.frame) > BIN:
                    continue
                right = [r for r in second if r[0] - raw < 15]
                b = occ.model(right, line)
                if not b or a[0] * b[0] <= 0:
                    continue
                if not (last < a[1] < raw and last < b[1] < raw and abs(a[1] - b[1]) <= 3):
                    continue
                # Allow a larger speed change than E only with tighter spatial
                # agreement, visible truncation and simultaneous witnesses.
                height = min(a[4], b[4])
                if (max(a[2], b[2]) > .05 * height or abs(a[3] - b[3]) > .10 * height
                        or abs(a[4] - b[4]) > .10 * height
                        or min(abs(a[0]), abs(b[0])) < .55 * max(abs(a[0]), abs(b[0]))):
                    continue
                when = (a[1] + b[1]) / 2
                foot = (a[3] + b[3]) / 2 + height
                if not self.lower <= foot <= self.upper or foot - left[-1][2] < .2 * height:
                    continue
                if occ.screen(index, {tid, other}, line, when, foot) < 3:
                    continue
                if not all(occ.distinct(part, tracks[k], when)
                           for k in witnesses for part in (left, right)):
                    continue
                joined = [r[:4] for r in left + right]
                for i in (len(left) - 1, len(left)):
                    joined[i][2] = foot
                pair = next((c for c in base.candidates(joined, line)
                             if c[0][0][0] == last and c[1][0][0] == raw), None)
                e = base.decide(pair, tid, line, POLICY) if pair else None
                if e and e.direction == h.direction and 0 <= t - e.frame <= MAX_LAG:
                    yield Hit(TARGET, tid, e.direction, e.raw, e.frame, e.x, e.y, "group_bridge", other)

    def recover(self, h, main, t):
        tracks = self.crop.tracks
        if self.select(h, main) != "added":
            return "blocked", []
        companions = [e for e in self.accepted if e.direction == h.direction
                      and abs(e.frame - h.frame) <= BIN and e.track != h.track
                      and occ.distinct(tracks[e.track], tracks[h.track], (e.raw + h.raw) / 2)]
        if not companions:
            return "no_companion", []
        possible = {e for c in companions for e in self.bridges(h, c, t)}
        if len(possible) != 1:
            return "ambiguous" if possible else "no_bridge", []
        bridge, = possible
        # F conservatively vetoes even a newly visible track with no possible
        # predecessor. For this group only, rule out impossible pending joins.
        # A fragment cannot acquire an earlier end from future observations.
        if self.select(bridge, main) == "pending_join":
            from copy import copy
            check = copy(main)
            ends = []
            for _, rows in occ.pieces(main.tracks, POLICY.gap):
                last = rows[-1][0]
                fit = occ.model([r for r in rows if last - r[0] < 15], main.target)
                if fit and last < fit[1] < last + POLICY.gap + 1:
                    ends.append(last)
            check.check_join = {raw: ids for raw, ids in main.check_join.items()
                                if any(1 <= raw - end - 1 <= POLICY.gap for end in ends)}
        else:
            check = main
        if self.select(bridge, check) != "added":
            return "blocked_bridge", []
        pair = [replace(h, mode="group_short"), bridge]
        used = {h.track, bridge.track, bridge.other}
        for prior in self.recovered + self.accepted + self.wait + [e for e in self.crop.recent if e != h]:
            if abs(prior.raw - h.raw) <= 10 + BIN and used.intersection((prior.track, prior.other)):
                return "repeat", []
        if any(occ.conflict(e, self.recovered, tracks) for e in pair):
            return "conflict", []
        return "added", pair

    def update(self, t, tracks, main, main_hits, end=False):
        added = super().update(t, tracks, main, main_hits, end)
        self.recovered = [e for e in self.recovered if t - e.frame <= MAX_LAG + BIN + 10]
        for h in tuple(self.short):
            if t - h.frame < MAX_LAG and not end:
                continue
            self.short.remove(h)
            if t - h.frame != MAX_LAG:
                self.group_stats["incomplete"] += 1
                continue
            status, pair = self.recover(h, main, t)
            self.group_stats[status] += 1
            self.group_decisions.append(dict(tick=h.frame, track=h.track, emitted=t,
                                             status=status, events=[vars(e) for e in pair]))
            self.recovered.extend(pair)
            added.extend(pair)
        return added
