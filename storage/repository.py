"""Persist each local Spark micro-batch as one SQL transaction and one Parquet file."""

from datetime import datetime, timezone
import hashlib
import json
import os
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq
from psycopg import sql
from psycopg.types.json import Jsonb

from storage.bootstrap import connect

KEY = ("site_id", "session_id", "camera_id", "zone_id", "window_start", "window_end")
UTC = pa.timestamp("us", tz="UTC")
WINDOW = pa.schema([
    *[(k, pa.string()) for k in KEY[:4]],
    ("window_start", UTC), ("window_end", UTC), ("batch_id", pa.int64()),
    *[(k, pa.int64()) for k in ("camera_windows", "zone_windows", "frames_observed",
                                "frames_missing", "person_count_end", "person_count_max",
                                "occupancy", "reported_inflow", "reported_outflow",
                                "inflow", "outflow", "forward", "reverse")],
    ("person_count_avg", pa.float64()),
    ("lines", pa.list_(pa.struct([("line_id", pa.string()), ("edge_id", pa.string()), ("count", pa.int64())]))),
])
SOURCES = {
    "metrics": ("camera_metrics", ("site_id", "session_id", "camera_id", "window_start", "window_end",
                                    "frames_observed", "frames_missing", "person_count_end",
                                    "person_count_avg", "person_count_max")),
    "snapshots": ("zone_state", ("site_id", "session_id", "zone_id", "window_start", "window_end",
                                 "occupancy", "inflow", "outflow")),
    "hits": ("zone_crossings", ("site_id", "session_id", "camera_id", "line_id", "track_id", "frame_id",
                                "line_type", "edge_id", "zone_id", "timestamp", "direction", "x", "y")),
}


def parse_time(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("Expected explicit timezone")
    return dt.astimezone(timezone.utc)


def read_batch(path, site, session, batch_id):
    if not (path / "_SUCCESS").is_file():
        raise ValueError("Incomplete Spark output")
    windows = []
    sources = {k: [] for k in SOURCES}
    seen = set()
    for part in sorted(path.glob("part-*.json")):
        with part.open(encoding="utf8") as stream:
            for row in map(json.loads, stream):
                if (row["site_id"], row["session_id"]) != (site, session):
                    raise ValueError("Mixed site or session")
                row["batch_id"] = batch_id
                for field in ("window_start", "window_end"):
                    row[field] = parse_time(row[field])
                key = tuple(row[k] for k in KEY)
                if key in seen:
                    raise ValueError("Duplicate window in one batch")
                seen.add(key)
                windows.append({k: row[k] for k in WINDOW.names})
                for name, (_, fields) in SOURCES.items():
                    for event in row[name]:
                        record = dict(site_id=site, session_id=session, camera_id=row["camera_id"],
                                      zone_id=row["zone_id"])
                        record.update(event)
                        if name == "hits" and record["line_type"] == "flow":
                            record["zone_id"] = None
                        for field in ("window_start", "window_end", "timestamp"):
                            if field in record:
                                record[field] = parse_time(record[field])
                        sources[name].append(tuple(record[k] for k in fields))
    windows.sort(key=lambda r: tuple(r[k] for k in KEY))
    for records in sources.values():
        records.sort(key=lambda r: r[:6])
    return windows, sources


def digest_of(windows, sources):
    content = json.dumps([windows, sources], default=str, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(content.encode()).hexdigest()


def write_parquet(path, windows):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        pq.write_table(pa.Table.from_pylist(windows, schema=WINDOW), temp, compression="snappy")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def insert_sql(table, fields, update=False):
    names = sql.SQL(",").join(map(sql.Identifier, fields))
    values = sql.SQL(",").join(sql.Placeholder() for _ in fields)
    statement = sql.SQL("INSERT INTO plaza.{} ({}) VALUES ({}) ").format(sql.Identifier(table), names, values)
    if not update:
        return statement + sql.SQL("ON CONFLICT DO NOTHING")
    keys = sql.SQL(",").join(map(sql.Identifier, KEY))
    changes = sql.SQL(",").join(sql.SQL("{0}=excluded.{0}").format(sql.Identifier(k)) for k in fields if k not in KEY)
    return statement + sql.SQL("ON CONFLICT ({}) DO UPDATE SET {} "
                               "WHERE minute_windows.batch_id < excluded.batch_id").format(keys, changes)


def persist(directory, site, session, batch_id):
    stem = f"{batch_id:012d}"
    windows, sources = read_batch(directory / "updates" / stem, site, session, batch_id)
    if not windows:
        return 0
    digest = digest_of(windows, sources)
    target = directory / "parquet" / f"{stem}.parquet"
    identity = (site, session, batch_id)
    with connect() as conn, conn.cursor() as cur:
        cur.execute("""INSERT INTO plaza.stream_batches(site_id,session_id,batch_id,digest,row_count)
                       VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING batch_id""",
                    (*identity, digest, len(windows)))
        if cur.fetchone() is None:
            cur.execute("""SELECT digest FROM plaza.stream_batches
                           WHERE site_id=%s AND session_id=%s AND batch_id=%s FOR UPDATE""", identity)
            if cur.fetchone()[0] != digest:
                raise ValueError("Conflicting replay. Use a new session for a different run.")
            try:
                intact = target.exists() and pq.read_table(target).to_pylist() == windows
            except (pa.ArrowInvalid, OSError):
                intact = False
            if not intact:
                write_parquet(target, windows)
            return 0
        for name, (table, fields) in SOURCES.items():
            if sources[name]:
                cur.executemany(insert_sql(table, fields), sources[name])
        cur.executemany(insert_sql("minute_windows", WINDOW.names, update=True),
                        [tuple(Jsonb(row[k]) if k == "lines" else row[k] for k in WINDOW.names) for row in windows])
        # The SQL ledger is the commit marker. If SQL rolls back after rename, retry rewrites this path.
        write_parquet(target, windows)
    return len(windows)
