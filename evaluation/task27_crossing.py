"""Experimental finite-line counter for V7 at 960x540, 10 FPS.

Independent of labels, camera names and deployment. Times are clip-relative.
Only real observations of the same ID are used. A sign change must first
meet the raw segment rule. A trailing mean then estimates the time at which
the tracked feet clear the line. Confirmation is recorded separately.
"""
from dataclasses import dataclass
from math import hypot, isfinite


@dataclass(frozen=True)
class Policy:
    gap: int = 3           # max missing frames between observations
    dwell: int = 2         # minimum elapsed frames on new side
    band: float = 4.0      # pixels
    smooth: int = 5        # trailing time window in frames
    guard: str = "motion"

    def __post_init__(self):
        if self.gap not in range(7) or self.dwell not in (2,3) or self.band not in (2,4):
            raise ValueError("Invalid confirmation parameters")
        if self.smooth not in (1,3,5,7,9) or self.guard not in ("resize","motion","shrink"):
            raise ValueError("Unknown smoothing or guard")


@dataclass(frozen=True)
class Event:
    line: str
    direction: str
    track: int
    raw: int
    frame: int
    confirmed: int
    x: float
    y: float
    max_missing: int


def _traces(rows, line):
    """Keep evidence only while a track stays continuous. Never bridge different IDs."""
    dx,dy=line["x2"]-line["x1"],line["y2"]-line["y1"]
    length=hypot(dx,dy)
    if not length or line["inside_side"] not in ("negative","positive"):
        raise ValueError("Invalid line")
    orientation=1 if line["inside_side"]=="positive" else -1
    nx,ny=-dy/length*orientation,dx/length*orientation
    trail=[]
    changes=[]
    for frame,x,y,top in rows:
        if not all(map(isfinite,(frame,x,y,top))) or not isinstance(frame,int) or top>=y:
            raise ValueError("Invalid observation")
        if trail and frame<=trail[-1][0]:
            raise ValueError("Track frames out of order")
        d=(x-line["x1"])*nx+(y-line["y1"])*ny
        if abs(d)<1e-7:
            continue
        if trail and trail[-1][-1]*d<0:
            prev=trail[-1]
            alpha=prev[-1]/(prev[-1]-d)
            ix=prev[1]+alpha*(x-prev[1])
            iy=prev[2]+alpha*(y-prev[2])
            t=((ix-line["x1"])*dx+(iy-line["y1"])*dy)/(length*length)
            if .05<=t<=.95:
                changes.append((len(trail),ix,iy))
        trail.append((frame,x,y,top,d))
    return trail,changes,ny


def candidates(rows, line):
    """Extract bounded windows. A later observation can only confirm a pending crossing."""
    trace,changes,ny=_traces(rows,line)
    for i,x,y in changes:
        raw=trace[i][0]
        left=[]
        for k in range(i-1,max(-1,i-10),-1):
            row=trace[k]
            if row[0]<raw-9 or row[-1]*trace[i][-1]>0:
                break
            left.append(row)
        right=[]
        for row in trace[i:i+10]:
            if row[0]>raw+9 or row[-1]*trace[i][-1]<0:
                break
            right.append(row)
        if not left or len(right)<2:
            continue
        yield left,right,x,y,ny


def continuous(a,b,limit):
    dt=b[0]-a[0]
    if not 1<=dt<=limit+1:
        return False
    if dt==1:
        return True
    # Reject a jump across the scene, including a same-ID reacquisition.
    body=max(a[2]-a[3],b[2]-b[3])
    return hypot(b[1]-a[1],b[2]-a[2])<=dt*max(10.,.28*body)


def decide(candidate, track, line, policy):
    left,right,ix,iy,ny=candidate
    start=right[0]
    raw=start[0]
    previous=start
    hist=[]
    for row in left:
        if not continuous(row,previous,policy.gap):
            break
        hist.append(row)
        previous=row
    if not hist or not any(abs(row[-1])>=policy.band for row in hist):
        return None
    if raw-left[0][0]>1 and (len(hist)<2 or abs(hist[1][-1])<=abs(hist[0][-1])):
        return None
    # Require real observations beyond the dead band. Missing frames do not
    # advance the evidence counter. A return before confirmation cancels it.
    side=1 if start[-1]>0 else -1
    previous=hist[0]
    located=None
    observed=[]
    stable=missing=0
    for row in right:
        if not continuous(previous,row,policy.gap):
            break
        f,x,y,top,d=row
        missing=max(missing,f-previous[0]-1)
        previous=row
        observed.append(row)
        if located is None:
            total=sum(p[-1] for p in hist+observed if f-p[0]<policy.smooth)
            if total*side>0:
                located=f
        stable=stable+1 if abs(d)>=policy.band else 0
        if located is None or stable<2 or f-raw<policy.dwell:
            continue
        anchor=hist[min(len(hist)-1,3)]
        _,ax,ay,atop,ad=anchor
        height=max(ay-atop,y-top)
        delta=d-ad
        resize=((y-top)-(ay-atop))*ny
        upper=delta-resize
        # A stationary person's box may shrink behind a passing pedestrian.
        if delta*resize>0 and abs(resize)>=max(9.,.18*height):
            if (abs(x-ax)<8 and abs(top-atop)<4) or upper*side<-8:
                return None
        # When legs disappear, a vertical box collapse is not evidence of
        # walking away. Receding people should also show upper body motion.
        if policy.guard=="shrink" and y-top < ay-atop and resize*side>0:
            if resize*side>max(5.,.07*height) and upper*side<.25*abs(delta):
                return None
            if abs(delta)<max(4.,.04*height):
                continue
        if policy.guard=="motion":
            if abs(delta)<max(4.,.045*height):
                continue
            if resize*side>max(6.,.09*height) and upper*side<.2*abs(delta):
                return None
        dirs=("IN","OUT") if line["line_type"]=="boundary" else ("FORWARD","REVERSE")
        return Event(line["line_id"],dirs[int(side<0)],track,raw,located,f,
                     round(ix,3),round(iy,3),missing)
    return None


def prepare(tracks,lines):
    for tid,rows in tracks.items():
        for line in lines:
            group=list(candidates(rows,line))
            if group:
                yield int(tid),line,group


def count(groups,policy):
    """Per track and line cooldown, including events in the warm-up."""
    output=[]
    for tid,line,group in groups:
        last=None
        for candidate in group:
            e=decide(candidate,tid,line,policy)
            if e is not None and (last is None or e.raw-last>10):
                output.append(e)
                last=e.raw
    return sorted(output,key=lambda e:(e.frame,e.line,e.direction,e.track))
