"""Paced, isolated Plaza E worker run. No broker, Flink, DB or web requests."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import csv
from dataclasses import replace
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import time
from uuid import uuid4

import numpy as np
from ai_service.config import load_yaml
from producer.plaza_replay import SOURCES, load_sources, frame_event
from streaming.contracts import encode_event
from streaming.live import LiveWindows
from workers.camera_events import build_counters
from workers.gpu_batch import LocalGPU, prefetched
from workers.inference_worker import Camera
from workers.plaza_e import MAX_LAG


def write(path, value):
    with path.open("x",encoding="utf8") as f:
        json.dump(value,f,allow_nan=False,indent=2)


def timeline(sources, stop):
    # Source clocks remain unchanged on disk. Reuse only the first frames
    # needed to cover the shortfall and two seconds of confirmation.
    for key,src in list(sources.items()):
        clock=src.clock
        if clock.fps!=10 or clock.ticks!=20983:
            raise ValueError("Wrong Plaza timeline")
        if stop<=clock.ticks:
            continue
        first=clock.source_frame(0)
        segments=tuple((a,min(b,clock.ticks+lag),lag) for a,b,lag in clock.segments)
        tail=(first,first+stop-clock.ticks,first-clock.ticks)
        sources[key]=replace(src,clock=replace(clock,ticks=stop,segments=(*segments,tail)))


def measure(out,seconds):
    if seconds%10 or not 10<=seconds<=2100:
        raise ValueError("Use 10 to 2100 s in complete windows")
    if shutil.disk_usage(out.parent).free<650*1024**2:
        raise RuntimeError("Not enough space for isolated measurement")
    out.mkdir(exist_ok=False)
    os.environ.update(PLAZA_CUDA_GRAPH="1",YOLO_OFFLINE="true",YOLO_AUTOINSTALL="false",
                      YOLO_CONFIG_DIR=str((out/"yolo").resolve()),MPLCONFIGDIR=str((out/"mpl").resolve()))
    cfg=load_yaml(SOURCES)
    sources=load_sources(cfg)
    length=seconds*10
    stop=length+20
    timeline(sources,stop)
    session=dict(session_id="plaza-E-"+uuid4().hex[:12],site_id=cfg["site_id"],start_tick=0,stop_tick=stop)
    files=[SOURCES,Path("configs/geometry.yaml"),Path("configs/app.yaml"),Path("artifacts/models/plaza-yolo26n-v7.pt"),
           Path(__file__),*[Path("workers",n+".py") for n in ("plaza_e","camera_events","inference_worker","gpu_batch")],
           *[Path("evaluation",n+".py") for n in ("task27_crossing","task27_phase","task27_occlusion")]]
    frozen={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    names=list(sources)
    if len(names)!=7 or names!=sorted(names):
        raise ValueError("Expected seven cameras in order")
    write(out/"protocol.json",dict(**session,created=datetime.now().isoformat(),counter="E",sources=names,
          seconds=seconds,measured_ticks=length,tail=20,loop_ticks=max(0,length-20983),
          source_fps=10,gpu_imgsz=640,sha256=frozen,free_bytes=shutil.disk_usage(out).free,
          scope="local worker through LiveWindows JSON and previews, no messaging, persistence service or browser"))
    with ExitStack() as stack:
        init=time.perf_counter()
        gpu=LocalGPU([(960,540)]*len(sources),640)
        cameras={k:Camera(src,960) for k,src in sources.items()}
        for c in cameras.values():
            stack.callback(c.close)
        counters=build_counters(sources,session,{k:c.size for k,c in cameras.items()},
                               {k:c.tracker.max_frames_lost for k,c in cameras.items()},counter="E")
        live=LiveWindows(session,sources,out)
        if live.delay!=20 or live.delay<=MAX_LAG:
            raise ValueError("Live windows close too early")
        pool=stack.enter_context(ThreadPoolExecutor(4))
        writer=stack.enter_context(ThreadPoolExecutor(1))
        list(pool.map(lambda c:c.seek(c.source.clock.source_frame(0)),cameras.values()))
        stream=stack.enter_context((out/"timing.csv").open("x",newline="",encoding="utf8"))
        cross=stack.enter_context((out/"events.csv").open("x",newline="",encoding="utf8"))
        states=stack.enter_context((out/"states.jsonl").open("x",encoding="utf8"))
        tracks=stack.enter_context((out/"tracks.bin").open("xb",buffering=1024*1024))
        pack=struct.Struct("<iBi5d").pack
        wr=csv.writer(stream)
        wr.writerow("tick,images,read_ms,start_ms,decode_ms,predict_ms,post_ms,done_ms,graph,tracks,events".split(","))
        cr=csv.writer(cross)
        cr.writerow("camera,line,direction,track,other,method,raw,tick,source_frame,emitted,delay_ticks,x,y".split(","))
        completed=[]
        published=Counter()
        frame_stats={}
        print("READY",session["session_id"],gpu.health,flush=True)
        startup=time.perf_counter()-init
        origin=time.perf_counter()
        wall=time.time_ns()/1e6
        issued=[]
        def ms():
            return (time.perf_counter()-origin)*1000

        def source():
            for t in range(stop):
                remaining=t*.1-(time.perf_counter()-origin)
                if remaining>0:
                    time.sleep(remaining)
                issued.append(ms())
                yield [frame_event(src,t,session["site_id"],session["session_id"]) for src in sources.values()]

        def consume(events,results,timing,started):
            t=events[0]["tick"]
            post=ms()
            rows,records=[],[]
            n=hits=0
            for item in events:
                cam=item["camera_id"]
                row=cameras[cam].update(item,results.get(cam))
                rows.append(row)
                counter=counters[cam]
                current=counter.update(row)
                for topic,record in current:
                    encode_event(topic,record)
                    published[topic]+=1
                    if topic=="zone-state":
                        states.write(json.dumps(record,separators=(",",":"))+"\n")
                records.extend(current)
                for h in counter.last_hits:
                    hits+=1
                    cr.writerow([cam,h.line,h.direction,h.track,h.other,h.mode,h.raw,h.frame,
                                 counter.clock.source_frame(h.frame),t,t-h.frame,h.x,h.y])
                n+=len(row["tracks"])
                idx=int(cam[-2:])
                for tr in row["tracks"]:
                    l,top,r,_=tr["bbox_xyxy"]
                    tracks.write(pack(t,idx,tr["track_id"],*tr["bottom_center_xy"],top,r-l,tr["confidence"]))
            live.update(rows,records,cameras)
            done=ms()
            completed.append(done)
            wr.writerow([t,len(results),round(issued[t],3),round(started,3),round(timing["decode_ms"],3),
                         round(timing["predict_ms"],3),round(done-post,3),round(done,3),
                         timing.get("graph_action"),n,hits])
            if t==length-1:
                frame_stats.update({name:dict(c.stats) for name,c in cameras.items()})
            if (t+1)%100==0:
                stream.flush()
                cross.flush()
                if (t+1)%600==0 or t==99:
                    free=shutil.disk_usage(out).free
                    print(t+1,"ticks",round(done/1000,3),"s",published["zone-crossings"],"crossings",
                          free//1024**2,"MiB free",flush=True)
                    if free<240*1024**2:
                        raise RuntimeError("Low disk space")
        batches=prefetched(source(),cameras,pool)
        stack.callback(batches.close)
        pending=None
        for events,batch in batches:
            timing,previews={},{}
            started=ms()
            results=gpu.infer(batch,cameras,timing,True,previews)
            if pending:
                pending.result()
            for key,img in previews.items():
                cameras[key].latest=img
            pending=writer.submit(consume,events,results,timing,started)
        pending.result()
        if len(completed)!=stop or any(c.windows for c in counters.values()):
            raise RuntimeError("Incomplete run")
        live_files=list((out/"live").glob("*.json"))
        if len(live_files)!=seconds//10:
            raise RuntimeError("Missing live windows")
        result=dict(**session,init_s=startup,start_unix_ms=wall,done_ms=completed[length-1],
                    final_ms=completed[-1],measured_cameras=frame_stats,windows=len(live_files),
                    messages_including_tail=dict(published),model=gpu.health,
                    timings_path="timing.csv",free_bytes=shutil.disk_usage(out).free)
        write(out/"summary.json",result)
        print("COMPLETE",result["windows"],round(length*7000/result["done_ms"],3),flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("out",type=Path)
    cli.add_argument("--seconds",type=int,default=2100)
    args=cli.parse_args()
    measure(args.out,args.seconds)
