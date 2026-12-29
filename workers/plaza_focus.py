"""Optional CAM07 detail view for Plaza E at imgsz=640, UTC/session independent.

Each tick still has seven real sources. The second pass reads only the top
of the decoded CAM07 image. Never feed patch tracks to the occupancy map.
"""
from collections import Counter
from dataclasses import replace

from evaluation.task27_occlusion import distinct
from workers.plaza_e import PlazaE, TARGET, MAX_LAG


LEFT, WIDTH, HEIGHT = 128, 640, 220
OFFSET = 1_000_000_000  # independent track namespace in zone-crossings
BIN = 6  # 0.6s guard across views, independent of scoring tolerance


class DetailGPU:
    """Separate CUDA graph keeps the original seven-image graph intact."""
    def __init__(self,source):
        from workers.gpu_batch import LocalGPU
        from workers.inference_worker import Camera
        if source.camera_id != "CAM07" or source.clock.fps!=10:
            raise ValueError("Expected synchronized CAM07")
        self.gpu=LocalGPU([(WIDTH,HEIGHT)],640)
        self.tracker=Camera(source,960)
        self.count=0

    def boxes(self,batch):
        for event,frame in zip(*batch[:2],strict=True):
            if event["camera_id"]!="CAM07":
                continue
            if frame.shape[:2]!=(540,960):
                raise ValueError("Expected Plaza image geometry")
            crop=frame[:HEIGHT,LEFT:LEFT+WIDTH].copy()
            result,=self.gpu._predict([crop])
            boxes=result.boxes.data.cpu().numpy().copy()
            boxes[:,[0,2]]+=LEFT
            self.count+=1
            return boxes
        return None

    def track(self,boxes):
        # Invoked only on the tracking thread, like the main seven trackers.
        import numpy as np
        if boxes is None:
            boxes=np.empty((0,6),dtype=np.float32)
        camera=self.tracker
        obs=camera.tracker.update(camera.boxes(boxes,(540,960)))
        tracks=[]
        for x,y,u,v,i,q,*_ in obs.tolist():
            y,v=max(y,0),min(v,HEIGHT)
            if u>x and v>y:
                tracks.append(dict(track_id=int(i)+OFFSET,bbox_xyxy=[x,y,u,v],
                                   confidence=q,bottom_center_xy=[(x+u)/2,v]))
        return tracks


class DetailFlow:
    """Only supplement a genuine crossing with evidence of hidden feet."""
    def __init__(self, lines):
        goal,=[ln for ln in lines if ln.line_id==TARGET]
        self.crop=PlazaE([goal],10)
        self.lower=goal.y1+.05*(goal.y2-goal.y1)
        self.upper=goal.y1+.15*(goal.y2-goal.y1)
        self.main=[]
        self.wait=[]
        self.accepted=[]
        self.stats=Counter()
        self.decisions=[]

    def evidence(self,h):
        # Work with the raw foot history on both sides. The same-ID branch
        # of E already requires a foreground cover and two height estimates.
        if h.mode=="two_ids" or not self.lower<=h.y<=self.upper:
            return "outside"
        rows=[r for r in self.crop.tracks[h.track] if abs(r[0]-h.raw)<=9]
        if min(sum(r[0]<h.raw for r in rows),sum(r[0]>=h.raw for r in rows))<4:
            return "short"
        if sum(r[2]>=self.lower for r in rows)<2:
            return "foot_outside"
        if h.mode=="same_id":
            return "eligible"
        close={t:(x,y) for t,x,y,*_ in rows if abs(t-h.raw)<=4 and y<self.lower}
        if len(close)<2:
            return "no_occlusion"
        covered=set()
        for k,group in self.crop.tracks.items():
            if k==h.track:
                continue
            for t,x,y,top,w,_ in group:
                if t in close:
                    cx,foot=close[t]
                    if abs(cx-x)<=w/2 and top<=foot<=y-4:
                        covered.add(t)
        return "eligible" if len(covered)>=2 else "no_cover"

    def select(self,h,main_counter):
        if any(e.direction==h.direction and abs(e.frame-h.frame)<=BIN and abs(e.y-h.y)<=30
               for e in self.main):
            return "main_match"
        # Do not race a pending upper-end correction from the full view.
        for raw in main_counter.check_endpoint:
            if abs(raw-h.frame)<=BIN:
                return "pending_main"
        for raw,ids in main_counter.check_join.items():
            if abs(raw-h.frame)<=BIN and main_counter.possible_join(raw,ids):
                return "pending_join"
        for e in self.accepted:
            if e.track==h.track and abs(e.raw-h.raw)<=10:
                return "repeat"
            if e.direction==h.direction and abs(e.frame-h.frame)<=BIN and not distinct(
                self.crop.tracks[e.track],self.crop.tracks[h.track],(e.raw+h.raw)/2):
                return "ambiguous"
        return "added"

    def update(self,t,tracks,main,main_hits,end=False):
        self.main.extend(e for e in main_hits if e.line==TARGET)
        self.main=[h for h in self.main if t-h.frame<=MAX_LAG+BIN]
        self.accepted=[h for h in self.accepted if t-h.frame<=MAX_LAG+10]
        for h in self.crop.update(t,tracks,end):
            status=self.evidence(h)
            if status=="eligible":
                self.wait.append(h)
            else:
                self.stats[status]+=1
        added=[]
        for h in sorted(self.wait,key=lambda e:(e.frame,e.track)):
            if not end and t-h.frame<MAX_LAG:
                continue
            status=self.select(h,main)
            self.stats[status]+=1
            self.decisions.append(dict(tick=h.frame,raw=h.raw,emitted=t,direction=h.direction,
                                       track=h.track,y=h.y,status=status))
            if status=="added":
                if t-h.frame>MAX_LAG:
                    raise ValueError("Late auxiliary count")
                self.accepted.append(h)
                added.append(replace(h,mode="focus"))
            self.wait.remove(h)
        return added

    def append(self,counter,tracks):
        t=counter.next_tick-1
        extra=self.update(t,tracks,counter.plaza_e,counter.last_hits,counter.next_tick==counter.stop)
        records=[]
        for h in extra:
            frame=counter.clock.source_frame(h.frame)
            if frame is None:
                raise ValueError("No CAM07 observation")
            records.append(("zone-crossings",dict(site_id=counter.site,session_id=counter.session,
                camera_id=counter.camera,line_id=h.line,line_type="flow",zone_id=None,edge_id=None,
                track_id=h.track,frame_id=frame,timestamp=counter.stamp(h.frame),
                direction=h.direction,x=h.x,y=h.y)))
        counter.last_hits.extend(extra)
        return records
