"""Virtual line counting (F04) + zone occupancy (F05).

Đếm riêng lượt qua biên zone (IN/OUT) và qua mặt cắt lối đi (FORWARD/REVERSE).

Nguyên tắc thiết kế (PROJECT_DESIGN_AND_DATA.md):
- §6.5: dùng vị trí đại diện bottom-center của bbox; tạo event khi quỹ đạo
  cắt qua line; tránh đếm lặp nhiều frame.
- §9.4: event có timestamp, edge_id, direction IN/OUT, count.
- Hướng IN/OUT phải định nghĩa theo topology, KHÔNG suy diễn.

Cách xác định cắt line an toàn với detection jitter:
1. Chiếu điểm (x, y) lên pháp tuyến của line -> giá trị signed distance `d`.
2. Dấu d đổi giữa 2 frame liên tiếp hoặc qua khoảng che ngắn đủ điều kiện.
3. Kiểm tra thêm: giao điểm phải nằm TRONG đoạn line (không nằm trên đường kéo dài).
4. Chỉ xác nhận khi track ở phía mới đủ lâu và vượt vùng đệm quanh line.

IN/OUT quy ước:
- `side_in` = phía được coi là "trong" (âm hoặc dương theo pháp tuyến).
- Đi từ ngoài vào trong  => IN.
- Đi từ trong ra ngoài  => OUT.

Không phụ thuộc ultralytics; chỉ pandas + numpy -> test được offline.
"""

from __future__ import annotations

import logging
import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

Point = tuple[float, float]


@dataclass(frozen=True)
class VirtualLine:
    """Đoạn thẳng ảo trên ảnh, đếm khi bottom_center của track đi qua."""

    line_id: str
    camera_id: str
    x1: float
    y1: float
    x2: float
    y2: float
    edge_id: str | None = None
    # Phía nào của line được coi là "trong"? "positive" hoặc "negative" của signed distance.
    inside_side: str = "positive"
    line_type: str = "boundary"
    zone_id: str | None = None

    def __post_init__(self) -> None:
        if self.line_type not in ("boundary", "flow"):
            raise ValueError(f"Line {self.line_id}: line_type không hợp lệ")
        if self.line_type == "flow" and self.zone_id is not None:
            raise ValueError("Line flow không gán lượt vào/ra cho zone")
        if self.x1 == self.x2 and self.y1 == self.y2:
            raise ValueError(f"Line {self.line_id}: hai đầu trùng nhau")
        if self.inside_side not in ("positive", "negative"):
            raise ValueError(f"Line {self.line_id}: inside_side phải là 'positive' hoặc 'negative'")

    # --- hình học ---------------------------------------------------------
    @property
    def length(self) -> float:
        return math.hypot(self.x2 - self.x1, self.y2 - self.y1)

    def signed_distance(self, x: float, y: float) -> float:
        """Khoảng cách có dấu tới đường thẳng chứa line.

        Dùng pháp tuyến (-dy, dx) chuẩn hoá; dấu dương khi điểm ở "bên trái hướng line".
        """
        dx, dy = self.x2 - self.x1, self.y2 - self.y1
        norm = math.hypot(dx, dy)
        if norm == 0:
            return 0.0
        nx, ny = -dy / norm, dx / norm
        return (x - self.x1) * nx + (y - self.y1) * ny

    def _projection_t(self, x: float, y: float) -> float:
        """Tham số t trong [0,1] nếu điểm chiếu nằm trên đoạn; ngoài khoảng = ngoài đoạn."""
        dx, dy = self.x2 - self.x1, self.y2 - self.y1
        seg_len2 = dx * dx + dy * dy
        if seg_len2 == 0:
            return -1.0
        return ((x - self.x1) * dx + (y - self.y1) * dy) / seg_len2

    def crosses(
        self,
        prev: Point,
        curr: Point,
        t_min: float = 0.0,
        t_max: float = 1.0,
    ) -> int | None:
        """Trả về +1 (IN/FORWARD), -1 (OUT/REVERSE) hoặc None nếu không cắt.

        t_min/t_max cho phép co lại đoạn hiệu dụng để tránh đếm sát mép ảnh.
        """
        d_prev = self.signed_distance(*prev)
        d_curr = self.signed_distance(*curr)
        # Điểm nằm ĐÚNG trên line: không sinh crossing ở bước này.
        # Quy ước: bỏ qua bước chạm line, crossing sẽ được phát hiện ở bước kế tiếp
        # khi có điểm thực sự ở phía bên kia -> tránh đếm 2 lần.
        eps = 1e-6
        if abs(d_prev) < eps or abs(d_curr) < eps:
            return None
        if (d_prev > 0) == (d_curr > 0):
            return None

        # điểm cắt
        alpha = d_prev / (d_prev - d_curr)
        cx = prev[0] + alpha * (curr[0] - prev[0])
        cy = prev[1] + alpha * (curr[1] - prev[1])
        t = self._projection_t(cx, cy)
        if not (t_min <= t <= t_max):
            return None

        positive_end = d_curr > 0
        if self.inside_side == "positive":
            return 1 if positive_end else -1
        return -1 if positive_end else 1


@dataclass
class LineCountingConfig:
    fps: float = 25.0
    # Tỉ lệ co đoạn hiệu dụng hai đầu (0.05 = bỏ 5% mỗi phía)
    margin_ratio: float = 0.05
    # Số điểm liên tiếp phải cùng phía để xác nhận (giảm nhiễu detection)
    min_consecutive: int = 2
    hysteresis_px: float = 4.0
    min_dwell_seconds: float = 0.0
    frame_step: int = 1
    # Khoảng cách tối thiểu giữa hai lần đếm cùng track trên cùng line.
    cooldown_seconds: float = 0.0
    # Thời lượng bị mất quan sát, không gồm 2 frame hai bên. Mặc định tắt.
    max_gap_seconds: float = 0.0
    # Set to zero to replay older counters or data without box geometry.
    occlusion_ratio: float = 0.0
    # Opt in per calibrated line. Other cameras keep the original counter.
    endpoint_consensus_lines: tuple[str, ...] = ()
    opposing_motion_lines: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if (self.min_consecutive < 1 or self.hysteresis_px < 0 or self.min_dwell_seconds < 0
                or self.frame_step < 1 or self.fps <= 0 or self.cooldown_seconds < 0
                or not math.isfinite(self.max_gap_seconds) or self.max_gap_seconds < 0
                or not 0 <= self.occlusion_ratio <= 1):
            raise ValueError("Cấu hình chống đếm lặp không hợp lệ")


@dataclass
class CrossingEvent:
    site_id: str
    session_id: str
    camera_id: str
    line_id: str
    edge_id: str | None
    track_id: int
    frame_id: int
    timestamp: str
    direction: str           # IN/OUT hoặc FORWARD/REVERSE
    x: float
    y: float
    count: int = 1
    line_type: str = "boundary"
    zone_id: str | None = None


def _iter_track_points(track: pd.DataFrame) -> Iterable[tuple[int, float, float, str, float | None]]:
    """Sinh (frame_id, x, y, timestamp) theo thứ tự frame."""
    for row in track.itertuples(index=False):
        ts = getattr(row, "timestamp", "")
        yield (int(row.frame_id), float(row.bottom_center_x), float(row.bottom_center_y),
               str(ts), getattr(row, "bbox_y1", None))


class CrossingTracker:
    """State for one track and one finite line, shared by CSV and streaming."""

    def __init__(self, line, cfg):
        self.line = line
        self.cfg = cfg
        self.stable = self.previous = self.pending = None
        self.last_frame = self.last_counted = None
        self.approaching = False
        self.streak = 0
        self.history = deque(maxlen=2)
        self.anchor = None
        self.check_motion = line.line_id in cfg.opposing_motion_lines
        self.edge_samples = None
        self.reject_edge = False
        if line.line_type == "flow" and line.line_id in cfg.endpoint_consensus_lines:
            self.radius = max(1, math.ceil(cfg.min_dwell_seconds * cfg.fps / cfg.frame_step))
            self.edge_samples = deque(maxlen=2 * self.radius + 1)

    def _unsupported_endpoint(self):
        """Check whether observations near an endpoint mostly fall outside the segment."""
        line, cfg = self.line, self.cfg
        t = line._projection_t(self.pending.x, self.pending.y)
        if (min(t, 1 - t) - cfg.margin_ratio) * line.length > cfg.hysteresis_px:
            return False
        # Reuse only observed samples around the crossing, up to confirmation.
        window = self.radius * cfg.frame_step
        votes = [clearance for frame, clearance in self.edge_samples
                 if abs(frame - self.pending.frame_id) <= window]
        # Keep ties and sub-pixel disagreements. A single interpolated
        # crossing is unreliable if most nearby observations lie outside.
        return (len(votes) >= cfg.min_consecutive and min(votes) <= -1.0
                and 2 * sum(v < 0 for v in votes) > len(votes))

    def _occluded(self, x, y, top):
        """Reject motion normal to the line explained by box resize alone."""
        if self.anchor is None or top is None or not math.isfinite(top) or top >= y:
            return False
        x0, y0, top0 = self.anchor
        # Pixel thresholds calibrated at 960x540.
        line = self.line
        delta = line.signed_distance(x, y) - line.signed_distance(x0, y0)
        height_change = (y-top) - (y0-top0)
        projected = height_change * (line.x2-line.x1) / line.length
        upper = delta - projected
        # Reappearance can move the bottom across a boundary while the
        # upper body is already travelling in the opposite direction.
        opposed = (self.check_motion and line.line_type == "boundary"
                   and upper * delta < 0 and abs(upper) > 2 * self.cfg.hysteresis_px)
        if not opposed and (abs(x-x0) >= 8 or abs(top-top0) >= 4):
            return False
        return (delta * projected > 0
                and abs(projected) >= max(10, self.cfg.occlusion_ratio * max(y-top, y0-top0)))

    def update(self, frame, x, y, ts, site_id, session_id, tid, *, top=None) -> CrossingEvent | None:
        line, cfg = self.line, self.cfg
        t_lo, t_hi = cfg.margin_ratio, 1.0 - cfg.margin_ratio
        max_missing = math.floor(cfg.max_gap_seconds * cfg.fps + 1e-9)
        labels = ("IN", "OUT") if line.line_type == "boundary" else ("FORWARD", "REVERSE")
        step = frame - self.last_frame if self.last_frame is not None else cfg.frame_step
        d = line.signed_distance(x, y)
        if self.edge_samples is not None:
            progress = line._projection_t(x, y)
            clearance = min(progress - t_lo, t_hi - progress) * line.length
            self.edge_samples.append((frame, clearance))
            # Freeze the vote even if a slow crossing needs longer to confirm.
            if self.pending and frame - self.pending.frame_id == self.radius * cfg.frame_step:
                self.reject_edge = self._unsupported_endpoint()
        if cfg.occlusion_ratio:
            if step != cfg.frame_step:
                self.history.clear()
            if top is None or not math.isfinite(top) or top >= y:
                self.history.clear()
                self.anchor = None
            else:
                if self.previous is not None and self.previous[2] * d < 0:
                    self.anchor = self.history[0] if self.history else None
                self.history.append((x, y, top))
        self.last_frame = frame
        if step > cfg.frame_step:
            # Chỉ nối cùng ID đã tiến về vạch từ phía ổn định. Không dùng
            # thời gian mất dấu để xác nhận lượt cũ hay nối cú nhảy xa.
            bridge = (
                step - cfg.frame_step <= max_missing and self.approaching
                and self.previous is not None and self.pending is None
                and abs(d) >= cfg.hysteresis_px and self.previous[2] * d < 0
                and math.hypot(x - self.previous[0], y - self.previous[1])
                <= line.length * step / cfg.fps
            )
            if not bridge:
                self.previous = None
            self.pending = None
            self.streak = 0
        self.approaching = False
        if abs(d) < 1e-6:
            self.streak = 0
            return None
        side = 1 if d > 0 else -1
        # Lưu giao điểm thực, kể cả khi cần thêm frame để xác nhận.
        if self.previous is not None:
            px, py, prev_d = self.previous
            self.approaching = (self.stable == side and prev_d * d > 0
                                and abs(prev_d) >= cfg.hysteresis_px
                                and abs(prev_d) > abs(d))
            if prev_d * d < 0:
                self.streak = 0
                direction = line.crosses((px, py), (x, y), t_lo, t_hi)
                self.pending = None
                if direction is not None:
                    self.reject_edge = False
                    alpha = prev_d / (prev_d - d)
                    # Qua khoảng che, dùng frame quan sát đầu tiên bên mới.
                    self.pending = CrossingEvent(
                        site_id=site_id, session_id=session_id,
                        camera_id=line.camera_id, line_id=line.line_id,
                        edge_id=line.edge_id, track_id=int(tid),
                        frame_id=frame, timestamp=ts,
                        line_type=line.line_type, zone_id=line.zone_id,
                        direction=labels[0] if direction > 0 else labels[1],
                        x=round(px + alpha * (x - px), 2),
                        y=round(py + alpha * (y - py), 2),
                    )
        self.previous = (x, y, d)
        if abs(d) < cfg.hysteresis_px:
            self.streak = 0
            return None
        if self.stable is None or side == self.stable:
            self.stable = side
            self.pending = None
            self.streak = 0
            return None
        self.streak += 1
        if self.streak < cfg.min_consecutive:
            return None
        # Sau mất dấu hoặc đi vòng đầu mút, chỉ đổi phía tham chiếu
        # khi đã đứng vững bên mới. Không tính lần đổi phía này.
        if self.pending is None and (self.streak - 1) * cfg.frame_step < cfg.min_dwell_seconds * cfg.fps:
            return None
        # Bỏ qua lượt chạm rồi quay về ngay. Giữ timestamp lúc cắt
        # để việc chờ xác nhận không đẩy sự kiện sang cửa sổ sau.
        if self.pending is not None and frame - self.pending.frame_id < cfg.min_dwell_seconds * cfg.fps:
            return None
        self.stable = side
        self.streak = 0
        if self.pending is not None:
            if self.reject_edge or self._occluded(x, y, top):
                self.pending = None
                return None
            # Vẫn cập nhật phía ổn định khi bỏ một lượt đảo chiều nhanh.
            # Dùng thời điểm cắt thực tế, không dùng thời điểm xác nhận.
            if (self.last_counted is None
                    or self.pending.frame_id - self.last_counted > cfg.cooldown_seconds * cfg.fps):
                self.last_counted = self.pending.frame_id
                event, self.pending = self.pending, None
                return event
            self.pending = None


def count_crossings(
    tracking: pd.DataFrame,
    lines: Sequence[VirtualLine],
    site_id: str,
    session_id: str,
    cfg: LineCountingConfig | None = None,
) -> list[CrossingEvent]:
    """Đếm sự kiện đi qua các virtual line.

    Args:
        tracking: tracking_results.csv dạng DataFrame (cần frame_id, track_id,
            bottom_center_x/y, timestamp, camera_id).
        lines: danh sách line cần đếm.
        site_id, session_id: gắn vào event.
        cfg: cấu hình.

    Returns:
        Danh sách CrossingEvent sắp theo (line_id, frame_id).
    """
    cfg = cfg or LineCountingConfig()
    if tracking.empty or not lines:
        return []

    required = {"frame_id", "track_id", "bottom_center_x", "bottom_center_y"}
    missing = required - set(tracking.columns)
    if missing:
        raise ValueError(f"tracking thiếu cột: {sorted(missing)}")

    df = tracking[tracking["track_id"].notna()].copy()
    df["track_id"] = df["track_id"].astype(int)

    events: list[CrossingEvent] = []

    for line in lines:
        cam_df = df[df["camera_id"] == line.camera_id] if "camera_id" in df.columns else df
        for tid, g in cam_df.groupby("track_id", sort=True):
            state = CrossingTracker(line, cfg)
            g = g.sort_values("frame_id").drop_duplicates("frame_id")
            for frame, x, y, ts, top in _iter_track_points(g):
                event = state.update(frame, x, y, ts, site_id, session_id, tid, top=top)
                if event is not None:
                    events.append(event)

    events.sort(key=lambda e: (e.line_id, e.frame_id))
    logger.info("line counting: %d event trên %d line", len(events), len(lines))
    return events


# --------------------------------------------------------------------------- zone occupancy


@dataclass(frozen=True)
class Zone:
    """Polygon zone theo toạ độ pixel."""

    zone_id: str
    camera_id: str
    polygon: tuple[Point, ...]   # >= 3 đỉnh, thứ tự kim đồng hồ hoặc ngược
    area_m2: float | None = None  # diện tích thực để tính density (tuỳ chọn)

    def __post_init__(self) -> None:
        if len(self.polygon) < 3:
            raise ValueError(f"Zone {self.zone_id}: cần >= 3 đỉnh")

    def contains(self, x: float, y: float) -> bool:
        """Point-in-polygon (ray casting)."""
        inside = False
        n = len(self.polygon)
        for i in range(n):
            x1, y1 = self.polygon[i]
            x2, y2 = self.polygon[(i + 1) % n]
            if (y1 > y) != (y2 > y):
                xint = (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1
                if x < xint:
                    inside = not inside
        return inside


def assign_zones(tracking: pd.DataFrame, zones: Sequence[Zone]) -> pd.DataFrame:
    """Gán zone_id cho từng detection theo bottom_center (point-in-polygon)."""
    if tracking.empty:
        return tracking
    df = tracking.copy()
    # Nhãn camera từ nguồn không chứng minh detection nằm trong polygon.
    df["zone_id"] = pd.NA

    for zone in zones:
        sub = df
        if "camera_id" in df.columns and zone.camera_id != "*":
            sub = df[df["camera_id"] == zone.camera_id]
        if sub.empty:
            continue
        hit = [
            zone.contains(float(x), float(y))
            for x, y in zip(sub["bottom_center_x"], sub["bottom_center_y"])
        ]
        df.loc[sub.index[np.array(hit, dtype=bool)], "zone_id"] = zone.zone_id

    return df


def zone_occupancy(
    tracking: pd.DataFrame,
    zones: Sequence[Zone],
    fps: float,
    window_seconds: float = 10.0,
    frame_times: dict[int, Any] | None = None,
) -> pd.DataFrame:
    """Trung bình trên mọi frame đã xử lý, kể cả frame trống.

    frame_times là timeline của một camera. Khi chỉ có CSV detection,
    giả định frame liên tục từ frame đầu tới frame cuối của từng camera.
    """
    if not zones or (tracking.empty and not frame_times):
        return pd.DataFrame()
    if fps <= 0 or window_seconds <= 0:
        raise ValueError("fps và window_seconds phải dương")
    df = assign_zones(tracking, zones)
    rows = []
    for zone in zones:
        cam = zone.camera_id
        camera = df if df.empty else df[df["camera_id"] == cam]
        if frame_times is not None:
            if not frame_times:
                continue
            ids = sorted(frame_times)
            times = pd.to_datetime([frame_times[i] for i in ids], utc=True)
            buckets = (times - times[0]) // pd.Timedelta(seconds=window_seconds)
            stamps = {i: t.isoformat() for i, t in zip(ids, times)}
        else:
            if camera.empty:
                continue
            first = int(camera.frame_id.min())
            ids = range(first, int(camera.frame_id.max()) + 1)
            buckets = np.arange(len(ids)) // max(1, round(window_seconds * fps))
            stamps = dict(zip(camera.frame_id, camera.timestamp)) if "timestamp" in camera else {}

        hits = camera if camera.empty else camera[camera.zone_id == zone.zone_id]
        counts = pd.Series(0, index=ids, dtype=int)
        unique = {}
        if not hits.empty:
            counts = hits.groupby("frame_id").size().reindex(ids, fill_value=0)
            windows = hits.frame_id.map(pd.Series(buckets, index=ids))
            unique = hits.groupby(windows)["track_id"].nunique().to_dict()
        for key, sub in counts.groupby(buckets):
            start, end = int(sub.index[0]), int(sub.index[-1])
            avg = float(sub.mean())
            rows.append({
                "camera_id": cam,
                "zone_id": zone.zone_id,
                "window_start_frame": start,
                "window_end_frame": end,
                "window_start": str(stamps.get(start, "")),
                "window_end": str(stamps.get(end, "")),
                "occupancy": round(avg, 2),
                "occupancy_max": int(sub.max()),
                "unique_tracks": int(unique.get(key, 0)),
                "density_persons_per_m2": round(avg / zone.area_m2, 4) if zone.area_m2 else None,
            })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- config


def validate_geometry_bounds(
    lines: Sequence[VirtualLine],
    zones: Sequence[Zone],
    frame_width: int,
    frame_height: int,
) -> list[str]:
    """Cảnh báo geometry vượt khung hình (lỗi hay gặp khi vẽ trên ảnh khác kích thước).

    Trả về danh sách message cảnh báo; rỗng nếu mọi toạ độ nằm trong frame.
    """
    warnings: list[str] = []

    def _check(name: str, pts: list[tuple[float, float]]) -> None:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if min(xs) < 0 or max(xs) > frame_width:
            warnings.append(
                f"{name}: x=[{min(xs):.0f},{max(xs):.0f}] vượt frame width={frame_width}"
            )
        if min(ys) < 0 or max(ys) > frame_height:
            warnings.append(
                f"{name}: y=[{min(ys):.0f},{max(ys):.0f}] vượt frame height={frame_height}"
            )

    for ln in lines:
        _check(f"line {ln.line_id}", [(ln.x1, ln.y1), (ln.x2, ln.y2)])
    for z in zones:
        _check(f"zone {z.zone_id}", list(z.polygon))
    return warnings


def load_lines_from_dict(data: dict) -> list[VirtualLine]:
    """Tạo danh sách VirtualLine từ config YAML đã parse."""
    out: list[VirtualLine] = []
    seen = set()
    for item in data.get("lines", []) or []:
        key = (item["camera_id"], item["line_id"])
        if key in seen:
            raise ValueError(f"Trùng line {key}")
        seen.add(key)
        out.append(
            VirtualLine(
                line_id=str(item["line_id"]),
                line_type=item.get("line_type", "boundary"),
                zone_id=item.get("zone_id"),
                camera_id=str(item["camera_id"]),
                x1=float(item["x1"]),
                y1=float(item["y1"]),
                x2=float(item["x2"]),
                y2=float(item["y2"]),
                edge_id=item.get("edge_id"),
                inside_side=str(item.get("inside_side", "positive")),
            )
        )
    return out


def load_zones_from_dict(data: dict) -> list[Zone]:
    """Tạo danh sách Zone từ config YAML đã parse."""
    out: list[Zone] = []
    for item in data.get("zones", []) or []:
        poly = tuple((float(p[0]), float(p[1])) for p in item["polygon"])
        out.append(
            Zone(
                zone_id=str(item["zone_id"]),
                camera_id=str(item["camera_id"]),
                polygon=poly,
                area_m2=float(item["area_m2"]) if item.get("area_m2") else None,
            )
        )
    return out
