"""Display paired camera feeds and one map of estimated people."""

from __future__ import annotations

import base64
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

import streamlit as st
from confluent_kafka import Consumer, KafkaException, TopicPartition

CAMERAS = ("CAM01", "CAM03")
MARKER_SOURCES = [*CAMERAS, "Both cameras"]
GROUND_FILE = Path(__file__).resolve().parents[1] / "configs" / "wildtrack_ground.json"
GROUND_BOUNDS = json.loads(GROUND_FILE.read_text())


class CameraFeed:
    def __init__(self) -> None:
        self.lock = Lock()
        self.latest = None
        self.consumer = Consumer({
            "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9092"),
            "group.id": "camera-demo-streamlit",
            "enable.auto.commit": False,
        })
        partition = TopicPartition("camera-demo-01-03-pairs", 0)
        try:
            low, high = self.consumer.get_watermark_offsets(partition, timeout=3)
            partition.offset = max(low, high - 1)
            self.consumer.assign([partition])
        except KafkaException:
            self.consumer.close()
            raise

    def read_latest(self) -> dict | None:
        with self.lock:
            for message in self.consumer.consume(num_messages=30, timeout=0):
                if message.error():
                    raise KafkaException(message.error())
                pair = json.loads(message.value())
                if pair.get("detector") and "ground_people" in pair:
                    if self.latest and pair["slot_start_ms"] <= self.latest["slot_start_ms"]:
                        continue
                    self.latest = pair
            return self.latest


@st.cache_resource
def camera_feed() -> CameraFeed:
    return CameraFeed()


def show_camera(pair: dict, camera: str) -> None:
    st.subheader(camera)
    field = camera.lower()
    image = pair.get(f"{field}_jpeg")
    if image is None:
        st.info("Frame unavailable in this time slot.")
        return
    st.image(base64.b64decode(image), width="stretch")
    capture = datetime.fromtimestamp(pair[f"{field}_capture_ms"] / 1000, timezone.utc)
    st.caption(f"Frame {pair[f'{field}_frame_id']} · {capture.isoformat(timespec='milliseconds')}")
    count = pair[f"{field}_person_count"]
    noun = "person" if count == 1 else "people"
    st.caption(f"{count} {noun} detected · YOLO inference {pair[f'{field}_inference_ms']:.1f} ms")


def show_ground_plane(people: list[dict] | None) -> None:
    st.subheader("Unified ground plane")
    if people is None:
        st.caption("Ground positions are available for the calibrated WILDTRACK replay.")
        return

    matched = sum(person["source"] == "Both cameras" for person in people)
    noun = "person" if len(people) == 1 else "people"
    st.caption(f"{len(people)} estimated {noun} · {matched} matched across cameras")
    st.vega_lite_chart(
        {
            "width": 750,
            "height": 250,
            "data": {"values": people},
            "mark": {"type": "point", "filled": True, "size": 85, "opacity": 0.86, "clip": True},
            "encoding": {
                "x": {
                    "field": "y_m", "type": "quantitative", "title": "Y (m)",
                    "scale": {"domain": GROUND_BOUNDS["y_m"], "nice": False},
                    "axis": {"tickMinStep": 3, "grid": True},
                },
                "y": {
                    "field": "x_m", "type": "quantitative", "title": "X (m)",
                    "scale": {"domain": GROUND_BOUNDS["x_m"], "nice": False},
                    "axis": {"tickMinStep": 3, "grid": True},
                },
                "color": {
                    "field": "source", "type": "nominal", "title": "Seen by",
                    "scale": {"domain": MARKER_SOURCES, "range": ["#2583db", "#e58323", "#7e57c2"]},
                },
                "shape": {
                    "field": "source", "type": "nominal", "title": "Seen by",
                    "scale": {"domain": MARKER_SOURCES, "range": ["circle", "diamond", "square"]},
                },
                "tooltip": [
                    {"field": "track_id", "type": "nominal", "title": "Map ID"},
                    {"field": "source", "type": "nominal", "title": "Seen by"},
                    {"field": "x_m", "type": "quantitative", "title": "X (m)", "format": ".2f"},
                    {"field": "y_m", "type": "quantitative", "title": "Y (m)", "format": ".2f"},
                ],
            },
        },
        width="content",
        key="unified-ground-plane",
    )
    if not people:
        st.caption("No detections inside the ground boundary in this frame.")


@st.fragment(run_every=0.1)
def display_video() -> None:
    try:
        pair = camera_feed().read_latest()
    except KafkaException:
        st.warning("Waiting for the Kafka connection.")
        return
    if pair is None:
        st.info("Waiting for PyFlink to publish paired camera frames and ground tracks.")
        return

    source = "Synthetic replay" if pair["source_type"] == "synthetic" else "Recorded video replay"
    skew = pair["skew_ms"]
    status = "One camera available" if skew is None else f"Capture skew {skew} ms"
    st.caption(f"{source} · {pair['detector']} · {status}")
    show_ground_plane(pair.get("ground_people"))
    for column, camera in zip(st.columns(len(CAMERAS)), CAMERAS, strict=True):
        with column:
            show_camera(pair, camera)


st.set_page_config(page_title="Plaza camera replay", layout="wide")
st.title("Plaza camera replay")
display_video()
