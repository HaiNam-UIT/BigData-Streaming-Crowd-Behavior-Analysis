"""Publish an isolated 32-second V7 replay with CAM07 offline for 10 seconds."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

from confluent_kafka import Producer

from ai_service.config import load_yaml
from producer.plaza_replay import SOURCES, broker, publish, session_sources
from streaming.contracts import PARTITIONER

START = 1200
STOP = 1520
GAP = ["CAM07", 1300, 1400]


def main(out):
    out.mkdir(parents=True, exist_ok=False)
    cfg = load_yaml(SOURCES)
    session = "gd63-" + uuid4().hex[:12]
    setup = dict(session_id=session, start_tick=START, stop_tick=STOP, test_gap=GAP)
    sources = session_sources(cfg, setup)
    producer = Producer({"bootstrap.servers": broker(), "enable.idempotence": True,
                         "partitioner": PARTITIONER, "allow.auto.create.topics": False,
                         "message.timeout.ms": 30000})
    report = publish(cfg, sources, session, START, STOP, 0, producer)
    report["test_gap"] = GAP
    (out / "delivery.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(session, report["delivered"], report["missing"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    main(parser.parse_args().out)
