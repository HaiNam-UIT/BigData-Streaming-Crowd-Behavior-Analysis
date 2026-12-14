"""Isolated micro-batches with duplicates, reordering and recovery. No writes to Kafka."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from evaluation.check_spark_stream import latest
from streaming.contracts import encode_event
from streaming.crowd_stream_job import aggregate, normalize, topology


def probe(spark, root):
    spark.conf.set("spark.sql.session.timeZone", "UTC")
    inbox = root / "input"
    inbox.mkdir(parents=True, exist_ok=False)
    site, owners, lines = topology()
    session = "gd35-probe"

    def send(batch, pairs):
        data = []
        for second, tid in pairs:
            event = dict(site_id=site, session_id=session, camera_id="CAM01", zone_id="Z_E",
                         line_id="L_E_01", line_type="boundary", direction="IN", edge_id=None,
                         frame_id=second * 10, track_id=tid, x=800, y=300,
                         timestamp=datetime.fromtimestamp(second, timezone.utc).isoformat())
            topic = "zone-crossings"
            k, v = encode_event(topic, event)
            data.append(json.dumps(dict(topic=topic, key=k.decode(), value=v.decode())))
        (inbox / f"{batch}.json").write_text("\n".join(data) + "\n", encoding="utf8")

    def start():
        raw = spark.readStream.schema("topic string, key string, value string").json(inbox.as_uri())
        result = aggregate(normalize(raw, session, site, owners, lines), 90)

        def save(frame, batch_id):
            frame.write.mode("overwrite").json((root / "updates" / f"{batch_id:012d}").as_uri())

        return (result.writeStream.outputMode("update").foreachBatch(save)
                .option("checkpointLocation", (root / "checkpoint").as_uri())
                .trigger(availableNow=True).start())

    # 200 s sets the watermark to 110 s. The minute [120,180) stays open.
    send(0, [(140, 1), (200, 2)])
    first = start()
    first.awaitTermination()
    before = latest(root)
    # Same hit, a second person in the same frame, an older but accepted hit,
    # then a record for [0,60) which has already expired.
    send(1, [(140, 1), (140, 3), (125, 4), (30, 5)])
    second = start()
    second.awaitTermination()
    after = latest(root)
    dropped = sum(o["numRowsDroppedByWatermark"] for b in second.recentProgress for o in b["stateOperators"])
    counts = {str(int(k[1].timestamp())): v["inflow"] for k, v in after.items()}
    if (first.id != second.id or len(before) != 2 or len(after) != 2
            or counts != {"120": 3, "180": 1} or dropped != 1):
        raise ValueError(f"Unexpected checkpoint or watermark result: {counts}, dropped={dropped}")
    report = dict(query_id=str(first.id), watermark_seconds=90, inputs=6, duplicate=1,
                  late_accepted=1, dropped_by_watermark=dropped, inflow_by_window_start=counts)
    (root / "verified.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(report)


if __name__ == "__main__":
    from pyspark.sql import SparkSession

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    spark = (SparkSession.builder.appName("Plaza-watermark-test")
             .config("spark.sql.shuffle.partitions", "2").getOrCreate())
    try:
        probe(spark, args.directory.resolve())
    finally:
        spark.stop()
