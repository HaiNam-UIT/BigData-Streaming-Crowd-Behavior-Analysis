"""Inject a failure after publishing Parquet in an isolated PostgreSQL session."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from psycopg.rows import dict_row

from evaluation.check_storage import history
from storage import repository
from storage.bootstrap import connect


def probe(directory, source_batch):
    session = "retry-gd36-" + uuid4().hex
    dest = directory / "updates" / "000000000000"
    dest.mkdir(exist_ok=False, parents=True)
    first = next(json.loads(line) for p in source_batch.glob("part-*.json")
                 for line in p.read_text(encoding="utf8").splitlines())
    first["session_id"] = session
    site = first["site_id"]
    (dest / "part-0.json").write_text(json.dumps(first), encoding="utf8")
    (dest / "_SUCCESS").touch()
    args = directory, site, session, 0
    publish = repository.write_parquet

    def fail_after_rename(path, rows):
        publish(path, rows)
        raise InterruptedError("Simulated failure between file rename and SQL commit")

    with patch.object(repository, "write_parquet", fail_after_rename):
        try:
            repository.persist(*args)
        except InterruptedError:
            pass
        else:
            raise AssertionError("Fault injection did not run")
    with connect() as conn:
        for table in ("minute_windows", "stream_batches", "zone_state", "camera_metrics", "zone_crossings"):
            if conn.execute(f"SELECT count(*) FROM plaza.{table} WHERE session_id=%s", (session,)).fetchone()[0]:
                raise AssertionError(f"Partial rows in {table}")
    if repository.persist(*args) != 1 or repository.persist(*args) != 0:
        raise AssertionError("Retry was not idempotent")
    with connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        counts = history(directory, cur, (site, session))
        if counts != (1, 1, 1) or len(list((directory / "parquet").glob("*.parquet"))) != 1:
            raise AssertionError("Unexpected versions after retry")
    report = dict(session=session, rows_after_rollback=0, files=1, windows=1, duplicate_updates=0)
    (directory / "verified.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("source_batch", type=Path, help="Non-empty GD3.6 updates/<batch_id>")
    args = parser.parse_args()
    probe(args.directory, args.source_batch)
