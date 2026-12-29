"""Connect the measured CAM07 detail pass to the ordinary event publisher."""
from dataclasses import dataclass

from workers.plaza_e import MAX_LAG
from workers.plaza_focus import DetailGPU
from workers.plaza_h import Zoom, ZoomFlow


@dataclass(frozen=True)
class DetailInput:
    tick: int
    frame: object
    boxes: object


class PlazaH:
    """Prepare crops on the GPU thread. Commit them in source order on the tracker thread."""

    def __init__(self, source, lines):
        self.detail = DetailGPU(source)
        self.zoom = Zoom()
        self.flow = ZoomFlow(lines, self.zoom)

    def prepare(self, tick, batch):
        # A missing CAM07 does not occupy a position in the compact GPU batch.
        frame = next((image for event, image in zip(*batch[:2], strict=True)
                      if event["camera_id"] == "CAM07" and event["tick"] == tick), None)
        return DetailInput(tick, frame, self.detail.boxes(batch))

    def append(self, counter, view):
        self.flow.remember(view.tick, view.frame)
        return self.flow.append(counter, self.detail.track(view.boxes))

    def summary(self):
        return dict(detail_views=self.detail.count, zoom_views=self.zoom.count,
                    focus=dict(self.flow.stats), group=dict(self.flow.group_stats),
                    zoom=dict(self.flow.zoom_stats), max_lag_ticks=MAX_LAG)
