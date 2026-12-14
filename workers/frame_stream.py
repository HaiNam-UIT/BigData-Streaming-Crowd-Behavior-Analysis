"""Read one replay session from Kafka, assembling ordered ticks across partitions."""

import json
from time import monotonic, time_ns

from confluent_kafka import TopicPartition

from producer.plaza_replay import TOPIC, frame_event
from streaming.contracts import PARTITIONS, encode_event


class TickBuffer:
    def __init__(self, sources, site, session, start, stop):
        if not sources or not session or not 0 <= start < stop <= min(s.clock.ticks for s in sources.values()):
            raise ValueError("Invalid session or tick range")
        self.sources, self.site, self.session = sources, site, session
        self.tick, self.stop = start, stop
        self.expected = dict.fromkeys(sources, start)
        self.partitions = {}
        self.pending = {}
        self.duplicates = 0

    def accept(self, partition, key, row):
        if (row["site_id"], row["session_id"]) != (self.site, self.session):
            return None
        name, tick = row["camera_id"], row["tick"]
        if name not in self.sources or key != name.encode():
            raise ValueError(f"Invalid camera or key: {name}")
        if self.partitions.setdefault(name, partition) != partition:
            raise ValueError(f"Partition changed: {name}")
        encode_event(TOPIC, row)
        if row != frame_event(self.sources[name], tick, self.site, self.session):
            raise ValueError(f"Unexpected source or timestamp: {name}/{tick}")
        if tick < self.expected[name]:
            self.duplicates += 1
            return None
        if tick != self.expected[name] or tick >= self.stop:
            raise ValueError(f"Expected {name}/{self.expected[name]}, got {tick}")
        self.expected[name] += 1
        self.pending.setdefault(tick, {})[name] = row
        current = self.pending[self.tick]
        if len(current) != len(self.sources):
            return None
        del self.pending[self.tick]
        self.tick += 1
        return [current[name] for name in self.sources]


def subscribe(consumer, report):
    """Use exact delivery offsets for replay, or the current ends for a new session."""
    bounds = report.get("offsets")
    if report["topic"] != TOPIC or bounds == {}:
        raise ValueError("Invalid camera-frames report")
    partitions = range(PARTITIONS) if bounds is None else map(int, bounds)
    assignment = []
    for p in partitions:
        low, high = consumer.get_watermark_offsets(TopicPartition(TOPIC, p), timeout=10)
        start = high
        if bounds is not None:
            start, end = bounds[str(p)]
            if not low <= start < end <= high:
                raise ValueError(f"Expired offsets on partition {p}. Replay the producer again.")
        assignment.append(TopicPartition(TOPIC, p, start))
    consumer.assign(assignment)


def consume_ticks(consumer, buffer, report, timeout=60, trace=None):
    # A hot partition must not fill memory while another one is still fetching.
    paused = {}
    bounds = report.get("offsets")
    last_progress = monotonic()
    while buffer.tick < buffer.stop:
        for p, tick in list(paused.items()):
            if tick < buffer.tick + 32:
                consumer.resume([TopicPartition(TOPIC, p)])
                del paused[p]
        if monotonic() - last_progress >= timeout:
            missing = set(buffer.sources) - buffer.pending.get(buffer.tick, {}).keys()
            raise TimeoutError(f"Tick {buffer.tick} missing Kafka events for {sorted(missing)}")
        msg = consumer.poll(0.25)
        if msg is None:
            continue
        if msg.error():
            raise RuntimeError(msg.error())
        p = msg.partition()
        row = json.loads(msg.value())
        batch = buffer.accept(p, msg.key(), row)
        if trace is not None and (row["site_id"], row["session_id"]) == (buffer.site, buffer.session):
            trace.append((row["tick"], row["camera_id"], p, msg.offset(), msg.timestamp()[1], time_ns() // 1000000))
        if bounds is not None and msg.offset() + 1 >= bounds[str(p)][1]:
            consumer.pause([TopicPartition(TOPIC, p)])
        elif row.get("session_id") == buffer.session and row.get("site_id") == buffer.site and row["tick"] >= buffer.tick + 64:
            consumer.pause([TopicPartition(TOPIC, p)])
            paused[p] = row["tick"]
        if batch is not None:
            yield batch
            last_progress = monotonic()
