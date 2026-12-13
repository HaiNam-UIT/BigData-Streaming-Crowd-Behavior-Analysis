"""Display the latest frame pair written by the Flink camera demo."""

from __future__ import annotations

import base64
import json
import os
from datetime import datetime, timezone
from threading import Lock

import streamlit as st
from confluent_kafka import Consumer, KafkaException, TopicPartition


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
                if pair.get("detector"):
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


@st.fragment(run_every=0.1)
def display_video() -> None:
    try:
        pair = camera_feed().read_latest()
    except KafkaException:
        st.warning("Waiting for the Kafka connection.")
        return
    if pair is None:
        st.info("Waiting for Flink to publish the first YOLO-processed frames.")
        return

    source = "Synthetic replay" if pair["source_type"] == "synthetic" else "Recorded video replay"
    skew = pair["skew_ms"]
    status = "One camera available" if skew is None else f"Capture skew {skew} ms"
    st.caption(f"{source} · {pair['detector']} · {status}")
    left, right = st.columns(2)
    with left:
        show_camera(pair, "CAM01")
    with right:
        show_camera(pair, "CAM03")


st.set_page_config(page_title="Plaza camera replay", layout="wide")
st.title("Plaza camera replay")
display_video()
