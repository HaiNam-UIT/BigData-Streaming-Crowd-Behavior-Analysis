"""Live, isolated GD3.1 check. Run after storage.bootstrap."""

from datetime import datetime, timedelta, timezone
import json
import os
from time import monotonic
from uuid import uuid4

from confluent_kafka import Consumer, Producer, TopicPartition
from confluent_kafka.admin import AdminClient, NewTopic
from dotenv import load_dotenv

from ai_service.config import REPO_ROOT, load_yaml
from storage.bootstrap import connect
from streaming.contracts import PARTITIONER, PARTITIONS, TOPICS, encode_event


def sample(site, camera, index, session):
    start = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=index)
    count = 0 if index == 0 else None
    return dict(site_id=site, session_id=session, camera_id=camera,
                window_start=start.isoformat(), window_end=(start + timedelta(seconds=1)).isoformat(),
                frames_observed=10 if index == 0 else 0, frames_missing=0 if index == 0 else 10,
                person_count_end=count, person_count_avg=count, person_count_max=count)


def roundtrip(config, topic, events):
    delivered = []
    producer = Producer({**config, "partitioner": PARTITIONER, "enable.idempotence": True,
                         "message.timeout.ms": 15000})
    for event in events:
        key, value = encode_event("camera-metrics", event)
        producer.produce(topic, key=key, value=value, on_delivery=lambda err, msg: delivered.append(err))
    if producer.flush(20) or len(delivered) != len(events) or any(delivered):
        raise RuntimeError(f"Kafka delivery failed: {delivered}")
    consumer = Consumer({**config, "group.id": topic, "enable.auto.commit": False})
    received, partitions = [], {}
    try:
        consumer.assign([TopicPartition(topic, n, 0) for n in range(PARTITIONS)])
        deadline = monotonic() + 20
        while len(received) < len(events) and monotonic() < deadline:
            msg = consumer.poll(1)
            if msg is None:
                continue
            if msg.error():
                raise RuntimeError(msg.error())
            row = json.loads(msg.value())
            key, _ = encode_event("camera-metrics", row)
            if key != msg.key() or partitions.setdefault(key, msg.partition()) != msg.partition():
                raise RuntimeError("Incorrect key or partition")
            received.append(row)
    finally:
        consumer.close()
    # Compare per camera, never assume global order across partitions.
    def by_camera(row):
        return row["camera_id"]

    if sorted(events, key=by_camera) != sorted(received, key=by_camera):
        raise RuntimeError("Missing, reordered or changed metrics")
    print("Partitions", {k.decode(): v for k, v in sorted(partitions.items())})
    return received


def check_db(conn, rows):
    statement = """
        INSERT INTO plaza.camera_metrics
            (site_id, session_id, camera_id, window_start, window_end, frames_observed,
             frames_missing, person_count_end, person_count_avg, person_count_max)
        VALUES (%(site_id)s, %(session_id)s, %(camera_id)s, %(window_start)s, %(window_end)s,
                %(frames_observed)s, %(frames_missing)s, %(person_count_end)s,
                %(person_count_avg)s, %(person_count_max)s)
        ON CONFLICT DO NOTHING
    """
    with conn.transaction(force_rollback=True), conn.cursor() as cur:
        cur.executemany(statement, rows)
        inserted = cur.rowcount
        cur.executemany(statement, rows)
        if inserted != len(rows) or cur.rowcount != 0:
            raise RuntimeError("Duplicate protection failed")
        cur.execute("""
            SELECT count(*) FILTER (WHERE person_count_end=0),
                   count(*) FILTER (WHERE person_count_end IS NULL)
            FROM plaza.camera_metrics WHERE site_id=%s AND session_id=%s
        """, (rows[0]["site_id"], rows[0]["session_id"]))
        if cur.fetchone() != (len(rows) // 2, len(rows) // 2):
            raise RuntimeError("Missing frames confused with empty frames")
    print(f"PostgreSQL: inserted {inserted}, duplicate inserts 0, test transaction rolled back")


def main():
    load_dotenv(REPO_ROOT / ".env")
    cfg = load_yaml(REPO_ROOT / "producer/video_sources.yaml")
    port = os.getenv("KAFKA_HOST_PORT", "9092")
    config = {"bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", f"127.0.0.1:{port}")}
    admin = AdminClient(config)
    topics = admin.list_topics(timeout=12).topics
    for name in TOPICS:
        if name not in topics or len(topics[name].partitions) != PARTITIONS:
            raise RuntimeError(f"Expected {PARTITIONS} partitions on {name}")
    print(f"Kafka: {len(TOPICS)} topics x {PARTITIONS} partitions")
    topic = "gd31-check-" + uuid4().hex
    test_topic = NewTopic(topic, num_partitions=PARTITIONS, replication_factor=1,
                          config={"retention.ms": "600000"})
    admin.create_topics([test_topic], request_timeout=15)[topic].result()
    try:
        events = [sample(cfg["site_id"], cam["camera_id"], t, topic)
                  for t in (0, 1) for cam in cfg["cameras"]]
        rows = roundtrip(config, topic, events)
    finally:
        # Only remove the fresh test topic created by this invocation.
        admin.delete_topics([topic], request_timeout=15)[topic].result()
    with connect() as db:
        check_db(db, rows)


if __name__ == "__main__":
    main()
