"""Pair camera frames by event time and publish one set of ground tracks."""

import json
import os
from pathlib import Path

from pyflink.common import Configuration, Duration, Time, Types, WatermarkStrategy
from pyflink.common.serialization import SimpleStringSchema
from pyflink.datastream import StreamExecutionEnvironment
from pyflink.datastream.connectors.kafka import (
    DeliveryGuarantee,
    KafkaOffsetsInitializer,
    KafkaRecordSerializationSchema,
    KafkaSink,
    KafkaSource,
)
from pyflink.datastream.functions import KeyedProcessFunction
from pyflink.datastream.state import MapStateDescriptor, StateTtlConfig, ValueStateDescriptor

from camera_pairing import CAMERAS, paired_frame, slot_end_ms
from fusion import TRACK_TIMEOUT_MS, Track, assign_tracks, pair_observations


FRAME_TOPIC = "camera-demo-01-03-frames"
PAIR_TOPIC = "camera-demo-01-03-pairs"


def is_camera_frame(frame: dict) -> bool:
    # Replay end markers still help Kafka's watermarks advance, but carry no image.
    return (
        frame["camera_id"] in CAMERAS
        and frame.get("jpeg_base64") is not None
        and frame.get("detections") is not None
        and frame.get("detector") is not None
    )


def replay_key(frame: dict) -> tuple[str, str]:
    return frame["site_id"], frame["session_id"]


def encode_pair(pair: dict) -> str:
    return json.dumps(pair, separators=(",", ":"))


def kafka_properties() -> dict[str, str]:
    protocol = os.getenv("KAFKA_SECURITY_PROTOCOL", "PLAINTEXT")
    properties = {"security.protocol": protocol}
    if protocol == "SASL_SSL":
        username = json.dumps(os.getenv("KAFKA_SASL_USERNAME", "$ConnectionString"))
        password = json.dumps(os.environ["KAFKA_SASL_PASSWORD"])
        properties.update({
            "sasl.mechanism": os.getenv("KAFKA_SASL_MECHANISM", "PLAIN"),
            "sasl.jaas.config": (
                "org.apache.kafka.common.security.plain.PlainLoginModule required "
                f"username={username} password={password};"
            ),
            "connections.max.idle.ms": "180000",
            "metadata.max.age.ms": "180000",
            "request.timeout.ms": "60000",
        })
    return properties


class PairAndFuse(KeyedProcessFunction):
    def __init__(self, bounds: dict[str, list[float]]) -> None:
        self.bounds = bounds

    def open(self, runtime_context):
        self.frames = runtime_context.get_map_state(
            MapStateDescriptor("pending-frames-by-slot", Types.LONG(), Types.PICKLED_BYTE_ARRAY())
        )
        # Event-time timers expire active tracks. TTL also clears inactive sessions
        # when a replay pauses and no new events advance the watermark.
        ttl = StateTtlConfig.new_builder(Time.hours(1)).build()
        tracks = MapStateDescriptor(
            "active-ground-tracks", Types.LONG(), Types.TUPLE([Types.DOUBLE(), Types.DOUBLE(), Types.LONG()])
        )
        tracks.enable_time_to_live(ttl)
        self.tracks = runtime_context.get_map_state(tracks)
        next_id = ValueStateDescriptor("next-ground-id", Types.LONG())
        next_id.enable_time_to_live(ttl)
        self.next_id = runtime_context.get_state(next_id)

        metrics = runtime_context.get_metrics_group()
        self.late_frames = metrics.counter("lateCameraFrames")
        self.pairs = metrics.counter("cameraWindows")
        self.matches = metrics.counter("crossCameraMatches")

    def process_element(self, frame: dict, ctx):
        end_ms = slot_end_ms(frame["capture_ms"])
        if end_ms <= ctx.timer_service().current_watermark():
            self.late_frames.inc()
            return

        frames = self.frames.get(end_ms) or {}
        camera = frame["camera_id"]
        existing = frames.get(camera)
        if existing is None or (frame["capture_ms"], frame["frame_id"]) > (
            existing["capture_ms"], existing["frame_id"]
        ):
            frames[camera] = frame
            self.frames.put(end_ms, frames)
        ctx.timer_service().register_event_time_timer(end_ms)

    def active_tracks(self, timestamp_ms: int) -> dict[int, Track]:
        active = {}
        expired = []
        for track_id, (x_m, y_m, last_seen_ms) in self.tracks.items():
            if timestamp_ms - last_seen_ms > TRACK_TIMEOUT_MS:
                expired.append(track_id)
            else:
                active[track_id] = Track((x_m, y_m), last_seen_ms)
        for track_id in expired:
            self.tracks.remove(track_id)
        return active

    def on_timer(self, timestamp, ctx):
        active = self.active_tracks(timestamp)
        frames = self.frames.get(timestamp)
        if frames is None:
            return

        self.frames.remove(timestamp)
        pair = paired_frame(frames, timestamp)
        observations = pair_observations(pair, self.bounds)
        people = None
        if observations is not None:
            next_id = self.next_id.value() or 1
            people, updates, updated_next_id = assign_tracks(observations, active, next_id, timestamp)
            for track_id, track in updates.items():
                self.tracks.put(track_id, (*track.position, track.last_seen_ms))
            if updates:
                self.next_id.update(updated_next_id)
                ctx.timer_service().register_event_time_timer(timestamp + TRACK_TIMEOUT_MS + 1)
            self.matches.inc(sum(person["source"] == "Both cameras" for person in people))
        self.pairs.inc()
        pair["ground_people"] = people
        yield pair


def main() -> None:
    brokers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:29092")
    kafka = kafka_properties()
    bounds_file = Path(__file__).resolve().parents[1] / "configs" / "wildtrack_ground.json"
    bounds = json.loads(bounds_file.read_text())
    config = Configuration()
    config.set_string("state.backend.type", "rocksdb")
    config.set_string("execution.checkpointing.storage", "filesystem")
    config.set_string("execution.checkpointing.dir", "file:///opt/flink/checkpoints")
    config.set_string("execution.checkpointing.incremental", "true")
    config.set_string("execution.checkpointing.externalized-checkpoint-retention", "RETAIN_ON_CANCELLATION")
    config.set_string("python.fn-execution.bundle.time", "50")
    env = StreamExecutionEnvironment.get_execution_environment(config)
    env.set_parallelism(1)
    env.get_config().set_auto_watermark_interval(100)
    env.enable_checkpointing(5_000)

    source = (
        KafkaSource.builder()
        .set_bootstrap_servers(brokers)
        .set_properties(kafka)
        .set_topics(os.getenv("KAFKA_DETECTIONS_TOPIC", FRAME_TOPIC))
        .set_group_id("camera-demo-pyflink")
        .set_starting_offsets(KafkaOffsetsInitializer.earliest())
        .set_value_only_deserializer(SimpleStringSchema())
        .build()
    )
    watermarks = WatermarkStrategy.for_bounded_out_of_orderness(Duration.of_millis(200))
    watermarks = watermarks.with_idleness(Duration.of_seconds(2))
    sink_builder = KafkaSink.builder().set_bootstrap_servers(brokers)
    for key, value in kafka.items():
        sink_builder.set_property(key, value)
    if kafka["security.protocol"] == "SASL_SSL":
        sink_builder.set_property("max.request.size", "1000000")
    sink = (
        sink_builder
        .set_record_serializer(
            KafkaRecordSerializationSchema.builder()
            .set_topic(os.getenv("KAFKA_RESULTS_TOPIC", PAIR_TOPIC))
            .set_value_serialization_schema(SimpleStringSchema())
            .build()
        )
        .set_delivery_guarantee(DeliveryGuarantee.AT_LEAST_ONCE)
        .build()
    )

    frames = env.from_source(source, watermarks, "Kafka camera detections").uid("camera-input")
    decoded = frames.map(json.loads, output_type=Types.PICKLED_BYTE_ARRAY()).name("Decode camera JSON")
    paired = (
        decoded.filter(is_camera_frame).name("Keep camera frames")
        .key_by(replay_key, key_type=Types.TUPLE([Types.STRING(), Types.STRING()]))
        .process(PairAndFuse(bounds), output_type=Types.PICKLED_BYTE_ARRAY())
        .name("Pair 100 ms frames and fuse ground tracks").uid("pair-and-fuse")
    )
    output = paired.map(encode_pair, output_type=Types.STRING()).name("Encode unified frames as JSON")
    output.sink_to(sink).name("Kafka unified people and camera views").uid("unified-camera-output")
    env.execute("PyFlink camera pairing and ground fusion")


if __name__ == "__main__":
    main()
