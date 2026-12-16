"""Run embedded Isolation Forest scoring on a stream of finalized Plaza feature vectors."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

import joblib
import numpy as np
import sklearn


def score(batch, model, features, threshold):
    valid = batch.status.eq("scored")
    if not batch.status.isin(["scored", "partial", "warmup"]).all():
        raise ValueError("Unknown row status")
    values = batch.loc[valid, features].to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("Non-finite feature")
    result = batch[["camera_id", "zone_id", "start_tick", "status"]].copy()
    result["score"] = np.nan
    begin = perf_counter()
    if len(values):
        result.loc[valid, "score"] = -model.score_samples(values)
    result["score_ms"] = 1000 * (perf_counter() - begin)
    result["flag"] = result.score.gt(threshold)
    return result


def run(folder):
    from pyspark.sql import SparkSession
    meta = json.loads((folder / "model.json").read_bytes())
    path = folder / "forest.joblib"
    if sha256(path.read_bytes()).hexdigest() != meta["model_sha256"] or sklearn.__version__ != meta["sklearn"]:
        raise ValueError("Model or scikit-learn version mismatch")
    forest = joblib.load(path)
    spark = (SparkSession.builder.appName("Plaza-GD54").master("local[2]")
             .config("spark.ui.enabled", "false").config("spark.ui.showConsoleProgress", "false")
             .config("spark.sql.adaptive.enabled", "false").getOrCreate())
    try:
        shared = spark.sparkContext.broadcast(forest)
        def predict(iterator):
            model = shared.value
            for batch in iterator:
                yield score(batch, model, meta["features"], meta["threshold"])

        inputs = str((folder / "inputs").resolve())
        source = (spark.readStream.schema(spark.read.parquet(inputs).schema)
                  .option("maxFilesPerTrigger", 1).parquet(inputs))
        schema = "camera_id string, zone_id string, start_tick long, status string, score double, score_ms double, flag boolean"
        sink = (source.mapInPandas(predict, schema).writeStream.format("parquet")
                .option("checkpointLocation", str((folder / "checkpoint").resolve()))
                .trigger(availableNow=True))
        def replay():
            q = sink.start(str((folder / "predictions").resolve()))
            q.awaitTermination()
            return q.id, [dict(batch=p["batchId"], rows=p["numInputRows"], ms=p["durationMs"]["triggerExecution"])
                          for p in q.recentProgress if p["numInputRows"]]

        query, progress = replay()
        second, extra = replay()
        if second != query or extra:
            raise ValueError("Checkpoint restart failed")
        report = dict(spark=spark.version, query=str(query), batches=progress, restart_rows=0,
                      model_sha256=meta["model_sha256"])
        if progress:
            (folder / "stream.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("Input rows", sum(p["rows"] for p in progress), "batches", len(progress), "restart rows 0")
    finally:
        spark.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("artifacts/runs/gd54"))
    run(parser.parse_args().out)
