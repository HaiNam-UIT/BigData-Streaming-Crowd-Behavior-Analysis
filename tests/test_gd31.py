import json

import pytest
import yaml
from jsonschema import ValidationError

from ai_service.config import REPO_ROOT
from streaming.contracts import TOPICS, encode_event

BASE = {"site_id": "PLAZA_01", "session_id": "session_001"}
START = "1970-01-01T00:00:00Z"
WINDOW = dict(**BASE, window_start=START, window_end="1970-01-01T00:00:01Z")
FRAME = dict(**BASE, camera_id="CAM07", tick=8378, frame_id=None, timestamp="1970-01-01T00:13:57.8Z",
             source_type="public_dataset", frame_status="missing")
METRIC = dict(**WINDOW, camera_id="CAM07", frames_observed=10, frames_missing=0,
              person_count_avg=0, person_count_max=0, person_count_end=0)
CROSSING = dict(**BASE, camera_id="CAM01", line_id="L_E_01", track_id=2, frame_id=12, timestamp=START,
                edge_id=None, zone_id="Z_E", direction="IN", line_type="boundary", x=773.47, y=389.89)
FORECAST = dict(**BASE, timestamp=START, target_type="zone", target_id="Z_E", horizon_minutes=3,
                prediction=2.5, model_version="gru-1")


@pytest.mark.parametrize("topic,event,key", [
    ("camera-frames", FRAME, "CAM07"),
    ("camera-frames", dict(FRAME, frame_status="available", tick=8379, frame_id=8390,
                           source_uri="processed/cam7.mp4"), "CAM07"),
    ("camera-metrics", METRIC, "CAM07"),
    ("camera-metrics", dict(METRIC, frames_observed=0, frames_missing=10, person_count_avg=None,
                            person_count_end=None, person_count_max=None), "CAM07"),
    ("zone-crossings", CROSSING, "CAM01:L_E_01"),
    ("zone-crossings", dict(CROSSING, line_type="flow", zone_id=None, direction="FORWARD",
                            edge_id="E_E_S"), "E_E_S"),
    ("zone-state", dict(WINDOW, zone_id="Z_E", occupancy=2, inflow=1, outflow=0), "Z_E"),
    ("edge-flow", dict(WINDOW, edge_id="E_E_S", flow=2), "E_E_S"),
    ("zone-forecasts", FORECAST, "Z_E"),
    ("edge-forecasts", dict(FORECAST, target_type="edge", target_id="E_E_S"), "E_E_S"),
    ("edge-forecasts", dict(FORECAST, target_type="route", target_id="R1"), "R1"),
    ("congestion-alerts", dict(alert_id="a", timestamp=START, site_id="PLAZA_01", zone_id="Z_E",
                                alert_type="CAMERA_OFFLINE", severity="warning",
                                evidence=dict(metric="gap", value=4, threshold=3)), "Z_E"),
])
def test_event_round_trip(topic, event, key):
    actual, payload = encode_event(topic, event)
    assert actual == key.encode() and json.loads(payload) == event


@pytest.mark.parametrize("topic,event", [
    ("camera-frames", dict(FRAME, frame_id=8378)),
    ("camera-frames", dict(FRAME, frame_id=10, frame_status="available")),
    ("camera-frames", dict(FRAME, timestamp="wrong")),
    ("camera-metrics", dict(METRIC, frames_observed=0, frames_missing=10)),
    ("camera-metrics", dict(METRIC, person_count_end=1)),
    ("camera-metrics", dict(METRIC, window_end=START)),
    ("zone-crossings", dict(CROSSING, direction="REVERSE")),
    ("zone-crossings", dict(CROSSING, line_type="flow")),
    ("zone-crossings", dict(CROSSING, zone_id=None)),
    ("edge-forecasts", FORECAST),
    ("zone-forecasts", dict(FORECAST, horizon_minutes=2)),
])
def test_invalid_event(topic, event):
    with pytest.raises((ValueError, ValidationError)):
        encode_event(topic, event)


def test_compose_and_local_configuration_match_contracts():
    compose = yaml.safe_load((REPO_ROOT / "docker-compose.yml").read_text(encoding="utf8"))
    services = compose["services"]
    init = services["kafka-init"]["command"][0]
    for topic in TOPICS:
        assert topic in init.replace(";", " ").split()
    assert "kafka-data:/var/lib/kafka/data" in services["kafka"]["volumes"]
    assert "postgres-data:/var/lib/postgresql/data" in services["postgres"]["volumes"]
    assert services["postgres"]["profiles"] == ["gd3"]
    assert all(services[name]["healthcheck"] for name in ("postgres", "kafka"))
    assert "camera-demo-01-03-frames" in init and "camera-demo-01-03-pairs" in init
