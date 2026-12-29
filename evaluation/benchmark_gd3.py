"""Supervise one live GD3 trial. Use scripts/benchmark_gd3.ps1 for the matrix."""

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

import psutil

from ai_service.config import REPO_ROOT
from producer.plaza_replay import broker
from streaming.crowd_stream_job import run


def millis():
    return time.time_ns() // 1_000_000


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        proc.wait(timeout=15)


def trial(root, count, mode, start, ticks, spark=None, dashboard=False, *, local_gpu=False, trigger=5,
          overlap=False, gpu_imgsz=None, preseek=False, counter=None):
    session = f"gd3bench-{mode}-{count}-{uuid4().hex[:10]}"
    directory = root / session
    worker = directory / "worker"
    directory.mkdir(parents=True)
    common = ["--start-tick", str(start), "--ticks", str(ticks), "--cameras"]
    common += [f"CAM{i:02d}" for i in range(1, count + 1)]
    if dashboard:
        counter = counter or ("H" if count == 7 else "E")
        if counter == "H":
            if count != 7 or gpu_imgsz not in (None, 640):
                raise ValueError("Use seven cameras at 640 for H or choose --counter E")
            local_gpu, overlap, gpu_imgsz = True, True, 640
    info = dict(session=session, mode=mode, cameras=count, start=start, ticks=ticks, saved_ms={}, resources=[])
    info.update(trigger_seconds=trigger, local_gpu=local_gpu, overlap=overlap, preseek=preseek or overlap)
    print("Trial", session, flush=True)
    if dashboard:
        from dashboard.live import announce
        if mode != "full" or start % 100 or ticks < 120:
            raise ValueError("Use full pipeline and at least 120 ticks starting on a 10 s boundary")
        info["dashboard"] = True
        info["counter"] = counter
        announce(directory, info, "running")

    def saved(batch):
        info["saved_ms"][batch] = millis()

    with ExitStack() as stack:
        def launch(name, args):
            log = stack.enter_context((directory / f"{name}.log").open("w", encoding="utf8"))
            proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, cwd=REPO_ROOT,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            stack.callback(stop, proc)
            return proc

        consumer = launch("worker", [sys.executable, "-u", "-m", "workers.inference_worker",
                                     "--live", session, "--out", str(worker), "--trace", "--publish-events",
                                     *(["--dashboard"] if dashboard else []),
                                     *(["--counter", counter] if counter else []),
                                     *(["--local-gpu"] if local_gpu else []),
                                     *(["--overlap"] if overlap else []),
                                     *(["--preseek"] if preseek else []),
                                     *(["--gpu-imgsz", str(gpu_imgsz)] if gpu_imgsz else []), *common])

        def stream():
            deadline = time.monotonic() + 120
            while "READY " not in (directory / "worker.log").read_text(encoding="utf8", errors="replace"):
                if consumer.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(f"Worker not ready. See {directory}/worker.log")
                time.sleep(.2)
            launch("gpu", ["nvidia-smi", "--query-gpu=timestamp,utilization.gpu,memory.used",
                           "--format=csv,noheader,nounits", "--loop-ms=1000"])
            producer = launch("producer", [sys.executable, "-u", "-m", "producer.plaza_replay",
                                           "--session-id", session, "--report", str(directory / "delivery.json"),
                                           *common])
            psutil.cpu_percent()
            deadline = time.monotonic() + 120 + ticks
            while consumer.poll() is None:
                if producer.poll() not in (None, 0) or time.monotonic() > deadline:
                    raise RuntimeError(f"Producer error or timeout. See {directory}")
                time.sleep(.5)
                info["resources"].append([millis(), psutil.cpu_percent(), psutil.virtual_memory().available // 1048576])
            if consumer.returncode or producer.wait(timeout=45):
                raise RuntimeError(f"Trial failed. See {directory}")
            info["worker_exit_ms"] = millis()

        if mode == "worker":
            stream()
        else:
            run(spark, session, directory / "spark", broker(), store=mode == "full",
                available=False, trigger=trigger, on_ready=stream, on_saved=saved)
    (directory / "trial.json").write_text(json.dumps(info), encoding="utf8")
    if dashboard:
        announce(directory, info, "done")
        deadline = time.monotonic() + 20
        expected = start + (ticks-20)//100*100
        while time.monotonic() < deadline:
            if (directory / f"paint-{expected}.json").exists():
                break
            time.sleep(.25)
        else:
            print("Missing browser acknowledgement", session, flush=True)
    print("Finished", session, flush=True)


def main():
    from dotenv import load_dotenv
    load_dotenv(REPO_ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--dashboard", action="store_true")
    parser.add_argument("--counter", choices=["E", "H", "legacy"])
    parser.add_argument("--preseek", action="store_true")
    parser.add_argument("--overlap", action="store_true")
    parser.add_argument("--gpu-imgsz", type=int, choices=(640, 768, 960))
    parser.add_argument("--local-gpu", action="store_true")
    parser.add_argument("--trigger", type=int, default=5)
    parser.add_argument("--mode", choices=["worker", "spark", "full"], required=True)
    parser.add_argument("--counts", nargs="+", type=int, choices=[1, 3, 7], required=True)
    parser.add_argument("--start", type=int, default=4670)
    parser.add_argument("--ticks", type=int, default=240)
    args = parser.parse_args()
    if args.counter and not args.dashboard:
        parser.error("--counter applies only to dashboard benchmarks")
    if args.dashboard and args.local_gpu:
        from dashboard import live
        live.CURRENT = args.out.resolve() / "current.json"
    spark = None
    if args.mode != "worker":
        from pyspark.sql import SparkSession
        spark = (SparkSession.builder.appName("Plaza-GD3-benchmark")
                 .config("spark.sql.shuffle.partitions", "2").config("spark.sql.ansi.enabled", "false")
                 .getOrCreate())
        spark.sparkContext.setLogLevel("WARN")
    try:
        for count in args.counts:
            try:
                trial(args.out.resolve(), count, args.mode, args.start, args.ticks, spark, args.dashboard,
                      local_gpu=args.local_gpu, trigger=args.trigger,
                      overlap=args.overlap, gpu_imgsz=args.gpu_imgsz, preseek=args.preseek, counter=args.counter)
            except BaseException:
                if args.dashboard:
                    from dashboard.live import current, announce
                    try:
                        meta, directory = current()
                        if (directory.parent == args.out.resolve() and meta["phase"] == "running"
                                and meta["count"] == count):
                            announce(directory, {**meta, "cameras": count}, "failed")
                    except Exception as exc:
                        print("Could not update dashboard status", exc, flush=True)
                raise
    finally:
        if spark is not None:
            spark.stop()


if __name__ == "__main__":
    main()
