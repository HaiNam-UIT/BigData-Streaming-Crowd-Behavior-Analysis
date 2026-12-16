"""Plaza GD3.5: Spark Structured Streaming over GD3.4 Kafka events."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

from ai_service.config import REPO_ROOT, load_yaml

TOPICS = ("camera-metrics", "zone-state", "zone-crossings")
FIELDS = """
site_id string, session_id string, camera_id string, zone_id string,
window_start timestamp, window_end timestamp, timestamp timestamp,
frames_observed long, frames_missing long, person_count_end long,
person_count_avg double, person_count_max long, occupancy long, inflow long, outflow long,
line_type string, line_id string, edge_id string, direction string, frame_id long, track_id long,
x double, y double
"""


def topology():
    cfg = load_yaml(REPO_ROOT / "producer/video_sources.yaml")
    geometry = load_yaml(REPO_ROOT / "configs/geometry.yaml")
    owners = {cam["zone_id"]: cam["camera_id"] for cam in cfg["cameras"]}
    if len(owners) != len(cfg["cameras"]) or len(set(owners.values())) != len(owners):
        raise ValueError("Expected one Plaza camera per zone")
    lines = {line["line_id"]: (line["camera_id"], line["line_type"]) for line in geometry["lines"]}
    return cfg["site_id"], owners, lines


def prepare(directory, config):
    directory.mkdir(parents=True, exist_ok=True)
    manifest = directory / "settings.json"
    if manifest.exists():
        if json.loads(manifest.read_text(encoding="utf8")) != config:
            raise ValueError("Changed session or state settings. Use a separate output directory.")
    elif any(directory.iterdir()):
        raise ValueError("Unknown checkpoint directory")
    else:
        manifest.write_text(json.dumps(config, indent=2), encoding="utf8")


def normalize(raw, session, site, owners, lines):
    from pyspark.sql import functions as f

    def lookup(mapping, field):
        return f.create_map(*[f.lit(v) for pair in mapping.items() for v in pair])[f.col(field)]

    df = (raw.selectExpr("topic", "cast(key as string) as kafka_key", "cast(value as string) as payload")
          .select("topic", "kafka_key", f.from_json("payload", FIELDS).alias("body"))
          .select("topic", "kafka_key", "body.*")
          .where((f.col("site_id") == site) & (f.col("session_id") == session)))
    camera, zone, crossing = [f.col("topic") == t for t in TOPICS]
    owner = lookup(owners, "zone_id")
    area = lookup({v: k for k, v in owners.items()}, "camera_id")
    boundary = f.col("line_type") == "boundary"
    right_line = ((lookup({k: v[0] for k, v in lines.items()}, "line_id") == f.col("camera_id"))
                  & (lookup({k: v[1] for k, v in lines.items()}, "line_id") == f.col("line_type")))
    right_direction = ((boundary & (area == f.col("zone_id")) & f.col("direction").isin("IN", "OUT"))
                       | ((f.col("line_type") == "flow") & f.col("zone_id").isNull()
                          & f.col("direction").isin("FORWARD", "REVERSE")))
    key = (f.when(camera, f.col("camera_id")).when(zone, f.col("zone_id"))
           .otherwise(f.coalesce("edge_id", f.concat_ws(":", "camera_id", "line_id"))))
    # A half-open upstream snapshot belongs to the minute before its exclusive end.
    event = f.when(crossing, f.col("timestamp")).otherwise(f.expr("window_end - INTERVAL 1 MICROSECOND"))
    span = ((f.col("window_start") < f.col("window_end"))
            & (f.date_trunc("minute", "window_start") == f.date_trunc("minute", event)))
    good = ((key == f.col("kafka_key")) & (
        (crossing & right_line & right_direction & (f.col("frame_id") >= 0) & (f.col("track_id") >= 0)
         & (f.col("x") >= 0) & (f.col("y") >= 0) & f.col("timestamp").isNotNull())
        | (camera & area.isNotNull() & span & f.expr("""
            frames_missing >= 0 AND (
              (frames_observed = 0 AND frames_missing > 0 AND person_count_end IS NULL
               AND person_count_avg IS NULL AND person_count_max IS NULL) OR
              (frames_observed > 0 AND person_count_end >= 0 AND person_count_avg >= 0
               AND person_count_max >= person_count_end AND person_count_max >= person_count_avg))
            """))
        | (zone & owner.isNotNull() & span & f.expr("""
            (occupancy IS NULL AND inflow IS NULL AND outflow IS NULL)
             OR (occupancy >= 0 AND inflow >= 0 AND outflow >= 0)
            """))))
    return df.select(
        "site_id", "session_id", "topic",
        f.when(zone, owner).otherwise(f.col("camera_id")).alias("camera_id"),
        f.when(zone, f.col("zone_id")).otherwise(area).alias("zone_id"),
        f.when(good, event).otherwise(f.raise_error("Invalid Plaza event, key or time span")).alias("event_time"),
        "window_start", "window_end", "frames_observed", "frames_missing", "person_count_end",
        "person_count_avg", "person_count_max", "occupancy", "inflow", "outflow",
        "line_id", "track_id", "frame_id", "direction", "edge_id", "line_type", "timestamp", "x", "y")


def aggregate(events, watermark, store=False):
    from pyspark.sql import functions as f

    # One stateful operator. Distinct identities are kept only for open minute windows.
    camera, zone, crossing = [f.col("topic") == t for t in TOPICS]
    metrics = f.struct("window_end", "window_start", "frames_observed", "frames_missing",
                       "person_count_end", "person_count_avg", "person_count_max")
    snapshots = f.struct("window_end", "window_start", "occupancy", "inflow", "outflow")
    hit_fields = ["line_id", "track_id", "frame_id", "direction", "edge_id"]
    if store:
        hit_fields.extend(["line_type", "timestamp", "x", "y"])
    hit = f.struct(*hit_fields)
    groups = (events.withWatermark("event_time", f"{watermark} seconds")
              .groupBy("site_id", "session_id", "camera_id", "zone_id",
                       f.window("event_time", "60 seconds", "60 seconds"))
              .agg(f.sort_array(f.collect_set(f.when(camera, metrics))).alias("metrics"),
                   f.sort_array(f.collect_set(f.when(zone, snapshots))).alias("snapshots"),
                   f.collect_set(f.when(crossing, hit)).alias("hits")))
    # Reject contradictory duplicates rather than summing two versions of a source record.
    unique = f.expr("""
        size(metrics) = size(array_distinct(transform(metrics, m -> struct(m.window_start,m.window_end))))
        AND size(snapshots) = size(array_distinct(transform(snapshots, z -> struct(z.window_start,z.window_end))))
        AND size(hits) = size(array_distinct(transform(hits, h -> struct(h.line_id,h.track_id,h.frame_id))))
    """)
    return (groups.where(f.when(unique, True).otherwise(f.raise_error("Conflicting Plaza event identity")))
            .selectExpr("site_id", "session_id", "camera_id", "zone_id",
                        "window.start AS window_start", "window.end AS window_end",
                        *(["metrics", "snapshots", "hits"] if store else []),
                        "size(metrics) AS camera_windows", "size(snapshots) AS zone_windows",
                        "aggregate(metrics, 0L, (n,m) -> n + m.frames_observed) AS frames_observed",
                        "aggregate(metrics, 0L, (n,m) -> n + m.frames_missing) AS frames_missing",
                        "array_max(metrics.person_count_max) AS person_count_max",
                        "element_at(filter(metrics,m -> m.frames_observed > 0),-1).person_count_end AS person_count_end",
                        """aggregate(metrics, 0D, (n,m) -> n + coalesce(m.person_count_avg * m.frames_observed,0D))
                           AS weighted_count""",
                        "element_at(snapshots,-1).occupancy AS occupancy",
                        "element_at(snapshots,-1).inflow AS reported_inflow",
                        "element_at(snapshots,-1).outflow AS reported_outflow",
                        *[f"size(filter(hits,h -> h.direction = '{d}')) AS {name}"
                          for d, name in zip(("IN", "OUT", "FORWARD", "REVERSE"),
                                             ("inflow", "outflow", "forward", "reverse"))],
                        """transform(array_sort(array_distinct(hits.line_id)), id -> named_struct(
                           'line_id',id, 'edge_id',element_at(filter(hits,h -> h.line_id=id),1).edge_id,
                           'count',size(filter(hits,h -> h.line_id=id)))) AS lines""")
            .withColumn("person_count_avg", f.when(f.col("frames_observed") > 0,
                                                   f.round(f.col("weighted_count") / f.col("frames_observed"), 4)))
            .drop("weighted_count"))


def run(spark, session, directory, brokers, watermark=90, available=True, trigger=5, live_seconds=None,
        store=False, on_ready=None, on_saved=None):
    site, owners, lines = topology()
    if not session.strip() or watermark < 1 or trigger < 1:
        raise ValueError("Expected session and positive watermark and trigger")
    settings = dict(site=site, session=session, watermark=watermark, window=60, brokers=brokers,
                    owners=owners, lines={k: list(v) for k, v in lines.items()})
    if store:
        from storage.repository import persist
        settings["storage"] = "postgres-parquet-v1"
    prepare(directory, settings)
    spark.conf.set("spark.sql.session.timeZone", "UTC")
    raw = (spark.readStream.format("kafka").option("kafka.bootstrap.servers", brokers)
           .option("subscribe", ",".join(TOPICS)).option("startingOffsets", "earliest")
           .option("failOnDataLoss", "true").load())
    result = aggregate(normalize(raw, session, site, owners, lines), watermark, store)

    def save(batch, batch_id):
        # A retry replaces the same batch. Read the highest batch ID per window.
        path = directory / "updates" / f"{batch_id:012d}"
        batch.write.mode("overwrite").option("ignoreNullFields", "false").json(path.as_uri())
        if store:
            persist(directory, site, session, batch_id)
        if on_saved is not None:
            on_saved(batch_id)

    writer = (result.writeStream.outputMode("update").foreachBatch(save)
              .option("checkpointLocation", (directory / "checkpoint").as_uri()))
    writer = writer.trigger(availableNow=True) if available else writer.trigger(processingTime=f"{trigger} seconds")
    start = perf_counter()
    query = writer.start()
    try:
        if on_ready is not None:
            query.processAllAvailable()
            on_ready()
            query.processAllAvailable()
        elif live_seconds is None:
            query.awaitTermination()
        elif not query.awaitTermination(live_seconds):
            query.processAllAvailable()
    finally:
        if query.isActive:
            query.stop()
    report = dict(session=session, query_id=str(query.id), elapsed_s=round(perf_counter() - start, 3),
                  batches=[dict(id=b["batchId"], source_rows=b["numInputRows"],
                                duration_ms=b["durationMs"].get("triggerExecution"),
                                watermark=b.get("eventTime", {}).get("watermark"),
                                dropped=sum(x["numRowsDroppedByWatermark"] for x in b["stateOperators"]),
                                updated=sum(x["numRowsUpdated"] for x in b["stateOperators"]))
                           for b in query.recentProgress])
    with (directory / "progress.jsonl").open("a", encoding="utf8") as stream:
        stream.write(json.dumps(report) + "\n")
    print(json.dumps(report), flush=True)
    return report


def main():
    from dotenv import load_dotenv
    from pyspark.sql import SparkSession

    load_dotenv(REPO_ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", nargs="+", required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--watermark", type=int, default=90, help="Allowed lateness in seconds")
    parser.add_argument("--trigger", type=int, default=5, help="Live micro-batch interval in seconds")
    parser.add_argument("--store", action="store_true", help="Commit each update to PostgreSQL and Parquet")
    parser.add_argument("--live", action="store_true", help="Keep consuming instead of AvailableNow")
    parser.add_argument("--live-seconds", type=int, help="Timed demo with a finite producer, drain before stop")
    parser.add_argument("--brokers", default=os.getenv("KAFKA_BOOTSTRAP_SERVERS",
                                                       "127.0.0.1:" + os.getenv("KAFKA_HOST_PORT", "9092")))
    args = parser.parse_args()
    if args.out is None:
        args.out = REPO_ROOT / "artifacts/runs" / ("gd3_6" if args.store else "gd3_5")
    if args.live_seconds is not None and (not args.live or args.live_seconds < 1):
        parser.error("--live-seconds needs --live and a positive duration")
    if args.live and len(args.session) != 1:
        parser.error("Run one live query per session")
    spark = (SparkSession.builder.appName("Plaza-GD3.5").config("spark.sql.shuffle.partitions", "2")
             .config("spark.sql.ansi.enabled", "false").getOrCreate())
    spark.sparkContext.setLogLevel("WARN")
    try:
        for name in args.session:
            if not name or name in (".", "..") or Path(name).name != name:
                parser.error("Invalid session directory name")
            run(spark, name, args.out.resolve() / name, args.brokers, args.watermark, not args.live, args.trigger,
                args.live_seconds, args.store)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
