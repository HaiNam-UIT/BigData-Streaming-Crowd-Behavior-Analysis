"""Audit committed Parquet history, PostgreSQL and GD3.4 Kafka records for one run."""

import argparse
from collections import Counter
import json
from pathlib import Path
from uuid import uuid4

from confluent_kafka import Consumer
from psycopg import sql
from psycopg.rows import dict_row
import pyarrow.parquet as pq

from evaluation.check_camera_events import read_events
from evaluation.check_spark_stream import verify
from producer.plaza_replay import broker
from storage.bootstrap import connect
from storage.repository import KEY, SOURCES, digest_of, parse_time, read_batch


def source_rows(consumer, cur, session, summary):
    counts = {}
    for table, fields in SOURCES.values():
        topic = table.replace("_", "-")
        expected = Counter()
        for row in read_events(consumer, topic, summary["analytics"][topic], summary["session"]):
            expected[tuple(parse_time(row[k]) if k in ("window_start", "window_end", "timestamp")
                           else row[k] for k in fields)] += 1
        cur.execute(sql.SQL("SELECT * FROM plaza.{} WHERE site_id=%s AND session_id=%s")
                    .format(sql.Identifier(table)), session)
        actual = Counter(tuple(row[k] for k in fields) for row in cur)
        if expected != actual:
            raise ValueError(f"{table} mismatch: missing {len(expected - actual)}, extra {len(actual - expected)}")
        counts[table] = len(actual)
    return counts


def history(directory, cur, session):
    cur.execute("""SELECT batch_id, digest, row_count FROM plaza.stream_batches
                   WHERE site_id=%s AND session_id=%s ORDER BY batch_id""", session)
    batches = cur.fetchall()
    if not batches:
        raise ValueError("No committed data")
    latest = {}
    versions = 0
    for batch in batches:
        number = batch["batch_id"]
        stem = f"{number:012d}"
        rows, sources = read_batch(directory / "updates" / stem, *session, number)
        if digest_of(rows, sources) != batch["digest"] or len(rows) != batch["row_count"]:
            raise ValueError(f"Wrong digest or count in batch {number}")
        stored = pq.read_table(directory / "parquet" / f"{stem}.parquet").to_pylist()
        if stored != rows:
            raise ValueError(f"Wrong Parquet content in batch {number}")
        versions += len(stored)
        for r in stored:
            latest[tuple(r[k] for k in KEY)] = r
    cur.execute("SELECT * FROM plaza.minute_windows WHERE site_id=%s AND session_id=%s", session)
    current = {tuple(r[k] for k in KEY): r for r in cur}
    if latest != current:
        raise ValueError("SQL windows differ from latest Parquet revisions")
    return len(batches), versions, len(current)


def check(directory, summary):
    checked = verify(directory, summary)
    session = tuple(summary["session"][k] for k in ("site_id", "session_id"))
    consumer = Consumer({"bootstrap.servers": broker(), "group.id": "storage-" + uuid4().hex,
                         "enable.auto.commit": False, "auto.offset.reset": "error"})
    try:
        with connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            counts = source_rows(consumer, cur, session, summary)
            batches, versions, current = history(directory, cur, session)
    finally:
        consumer.close()
    if current != checked["windows"]:
        raise ValueError("Missing SQL windows")
    return dict(session=session[1], source_rows=counts, cameras=checked["cameras"],
                sql_windows=current, parquet_files=batches, parquet_versions=versions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("runs", type=Path, nargs="+")
    args = parser.parse_args()
    for run in args.runs:
        summary = json.loads((run / "summary.json").read_text(encoding="utf8"))
        path = args.out / summary["session"]["session_id"]
        report = check(path, summary)
        (path / "storage_verified.json").write_text(json.dumps(report, indent=2), encoding="utf8")
        print(run.name, report["source_rows"], "windows", report["sql_windows"],
              "versions", report["parquet_versions"], flush=True)
