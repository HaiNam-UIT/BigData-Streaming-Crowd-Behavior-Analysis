"""GD3 wire contracts. Encode keys as UTF-8 with the Kafka Murmur2 partitioner."""

from datetime import datetime
from functools import lru_cache
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

SCHEMAS = Path(__file__).resolve().parents[1] / "schemas"
TOPICS = {
    "camera-frames": ("raw_frame", "camera_id"),
    "camera-metrics": ("camera_metrics", "camera_id"),
    "zone-crossings": ("zone_crossing", "edge_id"),
    "zone-state": ("zone_state", "zone_id"),
    "edge-flow": ("edge_flow", "edge_id"),
    "zone-forecasts": ("forecast", "target_id"),
    "edge-forecasts": ("forecast", "target_id"),
    "congestion-alerts": ("alert_event", "zone_id"),
}
PARTITIONS = 7
PARTITIONER = "murmur2_random"


@lru_cache
def validator(name):
    schema = json.loads((SCHEMAS / f"{name}.schema.json").read_text(encoding="utf8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def encode_event(topic: str, event: dict) -> tuple[bytes, bytes]:
    """Validate before send. For camera-frames, the value is metadata, not pixels."""
    name, field = TOPICS[topic]
    validator(name).validate(event)
    if topic == "camera-frames":
        if not {"tick", "frame_status"} <= event.keys():
            raise ValueError("A replay frame needs tick and frame_status")
        if event["frame_status"] == "available" and not event.get("source_uri"):
            raise ValueError("Missing source_uri for available frame")
    if "window_start" in event:
        if datetime.fromisoformat(event["window_start"]) >= datetime.fromisoformat(event["window_end"]):
            raise ValueError("window_end must be after window_start")
    if topic == "camera-metrics" and event["frames_observed"]:
        if event["person_count_max"] < max(event["person_count_end"], event["person_count_avg"]):
            raise ValueError("Inconsistent counts")
    if name == "forecast" and (event["target_type"] == "zone") != (topic == "zone-forecasts"):
        raise ValueError("Forecast topic does not match target_type")
    key = event[field]
    if topic == "zone-crossings" and key is None:
        key = f"{event['camera_id']}:{event['line_id']}"
    return key.encode("utf8"), json.dumps(event, allow_nan=False, separators=(",", ":")).encode("utf8")
