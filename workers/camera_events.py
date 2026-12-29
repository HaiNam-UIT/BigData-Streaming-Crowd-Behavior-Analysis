"""GD3.4. Publish window snapshots and confirmed crossings in event time."""

from collections import Counter
from dataclasses import asdict
from datetime import timedelta, timezone
from math import floor

from confluent_kafka import Producer

from ai_service.config import DEFAULT_CONFIG_PATH, load_yaml
from ai_service.virtual_line import (CrossingTracker, LineCountingConfig, load_lines_from_dict,
                                     load_zones_from_dict, validate_geometry_bounds)
from producer.plaza_replay import Delivery, broker
from streaming.contracts import PARTITIONER, PARTITIONS, encode_event

GEOMETRY = DEFAULT_CONFIG_PATH.with_name("geometry.yaml")
TOPICS = ("camera-metrics", "zone-state", "zone-crossings")


class CameraEvents:
    """One session and camera. Each zone has one owner in the Plaza geometry."""

    def __init__(self, source, session, zone, lines, cfg, camera_seconds, zone_seconds, track_buffer,
                 *, counter="legacy"):
        self.clock = source.clock
        self.site = session["site_id"]
        self.session = session["session_id"]
        self.camera = source.camera_id
        self.zone = zone
        self.lines = lines
        self.cfg = cfg
        if (zone.zone_id != source.zone_id or zone.camera_id != self.camera
                or {line.line_type for line in lines} != {"flow", "boundary"}
                or any(line.line_type == "boundary" and line.zone_id != zone.zone_id for line in lines)):
            raise ValueError(f"Unexpected geometry for {self.camera}")
        self.start = self.next_tick = session["start_tick"]
        self.stop = session["stop_tick"]
        self.camera_size = round(camera_seconds * self.clock.fps)
        self.zone_size = round(zone_seconds * self.clock.fps)
        if min(self.camera_size, self.zone_size) < 1:
            raise ValueError("Invalid window length")
        # Keep the stable side until ByteTrack can no longer reactivate the ID.
        # This does not extend the much shorter gap allowed for a crossing.
        # ByteTrack may still re-associate an ID after buffer+1 missing ticks
        # (CAM07, source frames 3991 to 4023). Retain its side, never bridge that gap.
        self.keep = max(track_buffer + 1, floor(max(cfg.max_gap_seconds, cfg.cooldown_seconds) * cfg.fps + 1e-9))
        self.states = {}
        self.windows = {}
        self.counts = []
        self.missing = 0
        self.plaza_e = None
        self.plaza_h = None
        self.last_hits = []
        if counter in ("E", "H"):
            from workers.plaza_e import PlazaE
            self.plaza_e = PlazaE(lines, self.clock.fps)
            if counter == "H" and self.camera == "CAM07":
                from workers.plaza_h_runtime import PlazaH
                self.plaza_h = PlazaH(source, lines)
        elif counter != "legacy":
            raise ValueError("Unknown line counter")

    def stamp(self, tick):
        return (self.clock.epoch.astimezone(timezone.utc) + timedelta(seconds=tick / self.clock.fps)).isoformat()

    def window(self, bucket, size):
        return dict(site_id=self.site, session_id=self.session,
                    window_start=self.stamp(max(self.start, bucket * size)),
                    window_end=self.stamp(min(self.stop, (bucket + 1) * size)))

    def update(self, row, *, view=None):
        tick = row["tick"]
        if (tick != self.next_tick or tick >= self.stop or row["camera_id"] != self.camera
                or row["session_id"] != self.session or row["site_id"] != self.site
                or row["frame_id"] != self.clock.source_frame(tick) or row["timestamp"] != self.stamp(tick)):
            raise ValueError(f"Unexpected row at {self.camera}/{tick}")
        observed = row["frame_status"] == "available"
        tracks = row["tracks"]
        count = row["detection_count"]
        if (row["frame_status"] not in ("available", "missing")
                or observed != (row["frame_id"] is not None) or observed != (count is not None)
                or len(tracks) > (count or 0) or len({t["track_id"] for t in tracks}) != len(tracks)):
            raise ValueError("Invalid observations")
        if self.plaza_h is not None:
            if (view is None or view.tick != tick or observed != (view.frame is not None)
                    or observed != (view.boxes is not None)):
                raise ValueError("CAM07 H requires the aligned detail view, including missing ticks")
        elif view is not None:
            raise ValueError("Unexpected CAM07 detail view")
        self.next_tick += 1
        out = []
        if observed:
            self.counts.append(count)
        else:
            self.missing += 1
        if self.next_tick % self.camera_size == 0 or self.next_tick == self.stop:
            counts = self.counts
            out.append(("camera-metrics", dict(
                **self.window(tick // self.camera_size, self.camera_size), camera_id=self.camera,
                frames_observed=len(counts), frames_missing=self.missing,
                person_count_end=counts[-1] if counts else None,
                person_count_avg=round(sum(counts) / len(counts), 2) if counts else None,
                person_count_max=max(counts, default=None))))
            self.counts, self.missing = [], 0

        bucket = tick // self.zone_size
        if bucket not in self.windows:
            self.windows[bucket] = dict(**self.window(bucket, self.zone_size), zone_id=self.zone.zone_id,
                                        occupancy=None, inflow=None, outflow=None)
        window = self.windows[bucket]
        if observed:
            if window["inflow"] is None:
                window.update(inflow=0, outflow=0)
            window["occupancy"] = sum(self.zone.contains(*t["bottom_center_xy"]) for t in tracks)

        if self.plaza_e is not None:
            self.last_hits = self.plaza_e.update(tick, tracks, self.next_tick == self.stop)
            for hit in self.last_hits:
                line = self.plaza_e.lines[hit.line]
                frame = self.clock.source_frame(hit.frame)
                if frame is None:
                    raise ValueError("E event without an observed source frame")
                if line["line_type"] == "boundary":
                    field = "inflow" if hit.direction == "IN" else "outflow"
                    self.windows[hit.frame // self.zone_size][field] += 1
                out.append(("zone-crossings", dict(
                    site_id=self.site, session_id=self.session, camera_id=self.camera,
                    line_id=hit.line, line_type=line["line_type"], edge_id=line["edge_id"] or None,
                    zone_id=line["zone_id"] or None, track_id=hit.track, frame_id=frame,
                    timestamp=self.stamp(hit.frame), direction=hit.direction, x=hit.x, y=hit.y)))
            # H supplements flow only. Publish the same records to Kafka and LiveWindows.
            if self.plaza_h is not None:
                out.extend(self.plaza_h.append(self, view))
            # Only D can add a boundary event, up to 12 ticks after a raw change.
            from workers.plaza_e import PHASE
            for index in list(self.windows):
                if self.next_tick < self.stop and (index+1)*self.zone_size+PHASE.horizon > self.next_tick:
                    break
                out.append(("zone-state", self.windows.pop(index)))
            return out

        for track in tracks:
            tid = track["track_id"]
            box = track.get("bbox_xyxy")
            for line in self.lines:
                key = (line.line_id, tid)
                if key not in self.states:
                    self.states[key] = CrossingTracker(line, self.cfg)
                # Elapsed time is measured in synchronized ticks. Keep the original frame on the wire.
                event = self.states[key].update(tick, *track["bottom_center_xy"], row["timestamp"],
                                                self.site, self.session, tid, top=box[1] if box is not None else None)
                if event is None:
                    continue
                if event.line_type == "boundary":
                    field = "inflow" if event.direction == "IN" else "outflow"
                    self.windows[event.frame_id // self.zone_size][field] += 1
                record = asdict(event)
                del record["count"]
                record["frame_id"] = self.clock.source_frame(event.frame_id)
                record["edge_id"] = record["edge_id"] or None
                record["zone_id"] = record["zone_id"] or None
                out.append(("zone-crossings", record))

        # Do not close a window while a track could still confirm a boundary crossing in it.
        # A gap always cancels a pending confirmation in CrossingTracker.
        waiting = set()
        for key, state in list(self.states.items()):
            if tick - state.last_frame > self.keep:
                del self.states[key]
            elif state.last_frame == tick and state.pending and state.line.line_type == "boundary":
                waiting.add(state.pending.frame_id // self.zone_size)
        for index in list(self.windows):
            if self.next_tick < self.stop and (index in waiting or (index + 1) * self.zone_size > self.next_tick):
                break
            out.append(("zone-state", self.windows.pop(index)))
        return out


def build_counters(sources, session, sizes, track_buffers, *, counter="legacy"):
    if counter == "H" and "CAM07" not in sources:
        raise ValueError("Counter H needs CAM07")
    geometry = load_yaml(GEOMETRY)
    zones = [z for z in load_zones_from_dict(geometry) if z.camera_id in sources]
    lines = load_lines_from_dict(geometry)
    if (geometry["site_id"] != session["site_id"] or len(zones) != len(sources)
            or len({z.zone_id for z in zones}) != len(sources)
            or {z.camera_id for z in zones} != set(sources)):
        raise ValueError("Expected one unique Plaza zone per camera")
    seconds = load_yaml(DEFAULT_CONFIG_PATH)["output"]["metrics_window_seconds"]
    result = {}
    for z in zones:
        src = sources[z.camera_id]
        selected = [line for line in lines if line.camera_id == z.camera_id]
        size = sizes[z.camera_id]
        if size != (960, 540) or validate_geometry_bounds(selected, [z], *size):
            raise ValueError(f"Expected geometry in 960 x 540 for {z.camera_id}")
        cfg = LineCountingConfig(fps=src.clock.fps, **geometry["line_counting"])
        result[z.camera_id] = CameraEvents(src, session, z, selected, cfg, seconds,
                                           geometry["zone_occupancy"]["window_seconds"], track_buffers[z.camera_id],
                                           counter=counter)
    return result


class EventPublisher:
    def __init__(self, counters):
        self.counters = counters
        self.producer = Producer({"bootstrap.servers": broker(), "enable.idempotence": True,
                                  "partitioner": PARTITIONER, "allow.auto.create.topics": False,
                                  "linger.ms": 5, "message.timeout.ms": 30000})
        topics = self.producer.list_topics(timeout=10).topics
        for topic in TOPICS:
            if topic not in topics or len(topics[topic].partitions) != PARTITIONS:
                raise RuntimeError(f"Check Kafka configuration for {topic}")
        self.deliveries = {topic: Delivery() for topic in TOPICS}
        self.sent = Counter()

    def update(self, row, *, view=None):
        self.producer.poll(0)
        records = self.counters[row["camera_id"]].update(row, view=view)
        for topic, record in records:
            key, value = encode_event(topic, record)
            delivery = self.deliveries[topic]
            delivery.check()
            while True:
                try:
                    self.producer.produce(topic, key=key, value=value, on_delivery=delivery)
                    break
                except BufferError:
                    self.producer.poll(0.1)
                    delivery.check()
            self.sent[topic] += 1
        return records

    def finish(self):
        if self.producer.flush(35):
            raise RuntimeError("Timed out delivering analytics")
        report = {}
        for topic, delivery in self.deliveries.items():
            delivery.check()
            if delivery.count != self.sent[topic]:
                raise RuntimeError(f"Missing deliveries on {topic}")
            report[topic] = dict(count=delivery.count, offsets=delivery.offsets)
        return report
