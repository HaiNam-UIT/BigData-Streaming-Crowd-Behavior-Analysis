"""Fail an isolated query after SQL commit, then restart the same checkpoint."""
import argparse
import json
from pathlib import Path
from time import perf_counter

from producer.plaza_replay import broker
from storage.bootstrap import connect
from streaming.crowd_stream_job import run

FAULT = "GD63_INTENTIONAL_POST_COMMIT_FAILURE"


def ledger(site, session):
    with connect() as db:
        rows = db.execute("""SELECT batch_id,digest,row_count FROM plaza.stream_batches
                             WHERE site_id=%s AND session_id=%s ORDER BY batch_id""",
                          (site, session)).fetchall()
    return [list(r) for r in rows]


def exercise(spark, out, phase):
    worker = json.loads((out / "worker/summary.json").read_bytes())
    session = worker["session"]["session_id"]
    site = worker["session"]["site_id"]
    if not session.startswith("gd63-") or session != json.loads((out / "delivery.json").read_bytes())["session_id"]:
        raise ValueError("Only a dedicated GD6.3 session can run the fault test")
    root = out / "spark"
    failure = out / "failure.json"
    checkpoint = root / "checkpoint"
    begin = perf_counter()

    def fail_after_commit(batch_id):
        rows = ledger(site, session)
        if not rows:
            return
        if len(rows) != 1 or rows[0][0] != batch_id:
            raise ValueError("Unexpected batch before fault")
        failure.write_text(json.dumps(dict(ledger=rows, batch=batch_id,
                           query=json.loads((checkpoint / "metadata").read_bytes())["id"])), encoding="utf8")
        raise RuntimeError(FAULT)

    if phase == "fault":
        if root.exists() or ledger(site, session):
            raise ValueError("Use a fresh session")
        from pyspark.errors import StreamingQueryException
        try:
            run(spark, session, root, broker(), store=True, on_saved=fail_after_commit)
        except StreamingQueryException as exc:
            if FAULT not in str(exc) or not failure.exists():
                raise
            fault = json.loads(failure.read_bytes())
            if (checkpoint / "commits" / str(fault["batch"])).exists():
                raise ValueError("Checkpoint had already advanced")
            print("Expected failure confirmed after durable write", fault, flush=True)
            return
        raise ValueError("Expected a failed batch")

    fault = json.loads(failure.read_bytes())
    if ledger(site, session) != fault["ledger"] or (checkpoint / "commits" / str(fault["batch"])).exists():
        raise ValueError("Expected an unacknowledged committed batch")
    attempted = []
    retry = run(spark, session, root, broker(), store=True, on_saved=attempted.append)
    seconds = perf_counter()-begin
    again = run(spark, session, root, broker(), store=True)
    if (retry["query_id"] != fault["query"] or again["query_id"] != fault["query"]
            or attempted.count(fault["batch"]) != 1 or any(b["source_rows"] for b in again["batches"])
            or not (checkpoint / "commits" / str(fault["batch"])).exists()
            or any(b["dropped"] for b in retry["batches"])
            or ledger(site, session) != fault["ledger"]):
        raise ValueError("Checkpoint replay mismatch")
    result = dict(session=session, query=fault["query"], retried_batch=fault["batch"],
                  ledger_before=fault["ledger"], ledger_after=ledger(site, session),
                  retry_seconds=round(seconds, 3), subsequent_input_rows=sum(b["source_rows"] for b in again["batches"]))
    (out / "restart.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    print("Recovery verified", result, flush=True)


if __name__ == "__main__":
    from pyspark.sql import SparkSession
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--phase", choices=("fault", "restart"), required=True)
    args = parser.parse_args()
    spark = (SparkSession.builder.appName("Plaza-GD6.3")
             .config("spark.sql.shuffle.partitions", "2").config("spark.sql.ansi.enabled", "false")
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")
    try:
        exercise(spark, args.out.resolve(), args.phase)
    finally:
        spark.stop()
