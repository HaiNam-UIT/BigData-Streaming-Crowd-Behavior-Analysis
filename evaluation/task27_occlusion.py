"""Occlusion checks for the upper endpoint of a near-vertical flow segment.

Uses only V7 track observations in 960x540 image coordinates at 10 Hz.
The caller explicitly selects the line. No clip times, camera names, ground
truth, detector changes or ID lists are used as inference rules.
"""
from collections import defaultdict
from dataclasses import dataclass
from math import hypot, isfinite
from statistics import median

if __package__:
    from . import task27_crossing as base
else:
    import task27_crossing as base


@dataclass(frozen=True)
class Options:
    window: int = 15
    # If the two sides disagree about height, use the smaller estimate.
    agreement: float = 0.05
    # Avoid large corrections on unreliable boxes.
    limit: float = 0.30


@dataclass(frozen=True)
class Addition:
    track: int
    other: int
    direction: str
    raw: int
    frame: int
    decided: int
    y: float
    projection: float
    mode: str


def validate(line, tracks):
    if (line['line_type']!='flow' or line['y2']<=line['y1'] or
            abs(line['x2']-line['x1'])>.05*(line['y2']-line['y1'])):
        raise ValueError("Expected a near-vertical top-to-bottom flow line")
    for rows in tracks.values():
        prev = None
        for row in rows:
            f,x,y,top,w,conf = row
            if (not all(map(isfinite,row)) or top>=y or w<=0 or not isinstance(f,int)
                    or (prev is not None and f<=prev)):
                raise ValueError("Invalid track or order")
            prev=f


def frame_index(tracks):
    index=defaultdict(list)
    for tid,rows in tracks.items():
        for row in rows:
            index[row[0]].append((tid,row))
    return index


def screen(index, excluded, line, when, y):
    """Number of distinct ticks with a nearer box covering the possible foot."""
    x=line['x1']+(y-line['y1'])*(line['x2']-line['x1'])/(line['y2']-line['y1'])
    ts=range(round(when)-2,round(when)+3)
    return sum(any(k not in excluded and top<=y<=bottom-4 and abs(cx-x)<=width/2
                   for k,(_,cx,bottom,top,width,_) in index.get(t,())) for t in ts)


def local(run, i, sign, when, window):
    """Stop at an ID gap. Drop central boxes for the height estimate."""
    result=[]
    prev=run[i][0]
    while 0<=i<len(run):
        row=run[i]
        delta=sign*(row[0]-when)
        if delta>window or abs(row[0]-prev)>7:
            break
        if delta>=2:
            result.append(row)
        prev=row[0]
        i+=sign
    return result


def upper_height(rows):
    # The second largest ignores a single stretched box.
    return sorted(y-top for f,x,y,top,w,score in rows)[-2]


def restore(rows, j, when, options):
    left=local(rows,j-1,-1,when,options.window)
    right=local(rows,j,1,when,options.window)
    if min(len(left),len(right))<5:
        return None
    h1,h2=upper_height(left),upper_height(right)
    h=min(h1,h2)
    if abs(h1-h2)<=options.agreement*h:
        h=(h1+h2)/2
    around=[row for row in rows[max(0,j-3):j+3] if abs(row[0]-when)<=options.window]
    top=median(r[3] for r in around)
    return h1,h2,h,top+h


def distinct(a,b,center):
    """Require simultaneous spatially distinct boxes for nearby different IDs."""
    other={row[0]:row for row in b}
    separated=0
    for t,x,y,top,w,score in a:
        if abs(t-center)>10 or t not in other:
            continue
        _,bx,by,bt,bw,_=other[t]
        if abs(x-bx)>.45*min(w,bw) or abs(top-bt)>.25*min(y-top,by-bt):
            separated+=1
    return separated>=2


def conflict(event, registered, tracks):
    for prior in registered:
        if abs(prior.raw-event.raw)>10:
            continue
        if {event.track,event.other}.intersection((prior.track,prior.other))-{0}:
            return True
        if prior.direction==event.direction and not distinct(
                tracks[prior.track],tracks[event.track],(prior.raw+event.raw)/2):
            return True
    return False


def supplement(tracks, line, existing, policy, options=Options()):
    validate(line,tracks)
    by_frame=frame_index(tracks)
    length=hypot(line['x2']-line['x1'],line['y2']-line['y1'])
    step=(line['y2']-line['y1'])/length
    trace_log=[]
    pending=[]
    for tid,rows in tracks.items():
        basic=[r[:4] for r in rows]
        trace,_,_=base._traces(basic,line)
        where={r[0]:i for i,r in enumerate(basic)}
        for a,b in zip(trace,trace[1:]):
            if a[-1]*b[-1]>=0:
                continue
            alpha=a[-1]/(a[-1]-b[-1])
            raw=b[0]
            y=a[2]+alpha*(b[2]-a[2])
            projection=(y-line['y1'])/(line['y2']-line['y1'])
            if not 0<=projection<.05:
                continue
            when=a[0]+alpha*(raw-a[0])
            log=dict(track=tid,raw=raw,direction='FORWARD' if b[-1]>0 else 'REVERSE',
                     y=round(y,3),outside_px=round((.05-projection)*length,3),
                     missing=raw-a[0]-1,left_height=None,right_height=None,
                     restored_y=None,screen_frames=None,result='gap',frame=None)
            trace_log.append(log)
            if raw-a[0]-1>policy.gap:
                continue
            info=restore(rows,where[raw],when,options)
            if info is None:
                log['result']='insufficient_history'
                continue
            h1,h2,h,foot=info
            log.update(left_height=round(h1,3),right_height=round(h2,3),restored_y=round(foot,3))
            # Re-evaluate the intersection against the original finite segment.
            t=(foot-line['y1'])/(line['y2']-line['y1'])
            if not .05<=t<=.95:
                log['result']='outside'
                continue
            if (foot-y)*step>options.limit*h:
                log['result']='large_change'
                continue
            log['screen_frames']=screen(by_frame,{tid},line,when,foot)
            if log['screen_frames']<2:
                log['result']='no_cover'
                continue
            # A finite intersection must still exist after the correction.
            # The counter's full sign, dwell, gap and motion checks still apply.
            corrected=list(basic)
            for r in (a,b):
                i=where[r[0]]
                corrected[i]=[r[0],r[1],foot,r[3]]
            cand=next((c for c in base.candidates(corrected,line)
                       if c[1][0][0]==raw and c[0][0][0]==a[0]),None)
            e=base.decide(cand,tid,line,policy) if cand else None
            if e is None or e.direction!=log['direction']:
                log['result']='motion'
                continue
            # D uses C's clock for a nearly vertical flow line.
            addition=Addition(tid,0,e.direction,raw,e.frame,max(e.confirmed,raw+options.window),
                              e.y,round(t,6),'same_id')
            pending.append((addition,log))
    accepted=[]
    for add,log in sorted(pending,key=lambda pair:(pair[0].raw,pair[0].track)):
        if conflict(add,list(existing)+accepted,tracks):
            log['result']='duplicate_risk'
            continue
        log.update(result='added',frame=add.frame)
        accepted.append(add)
    return accepted,trace_log


def pieces(tracks,gap):
    for tid,rows in tracks.items():
        start=0
        for i in range(1,len(rows)+1):
            if i==len(rows) or rows[i][0]-rows[i-1][0]>gap+1:
                if i-start>=8:
                    yield tid,rows[start:i]
                start=i


def model(rows,line):
    # Regression in local time for stability at large frame indices.
    vals,_,_=base._traces([r[:4] for r in rows],line)
    if len(vals)<8:
        return None
    x=sum(r[0] for r in vals)/len(vals)
    y=sum(r[-1] for r in vals)/len(vals)
    v=sum((r[0]-x)*(r[-1]-y) for r in vals)/sum((r[0]-x)**2 for r in vals)
    if abs(v)<1:
        return None
    error=(sum((r[-1]-y-v*(r[0]-x))**2 for r in vals)/len(vals))**.5
    return v,x-y/v,error,median(r[3] for r in rows),upper_height(rows)


def bridge(tracks,line,existing,policy):
    """Secondary test only. Join unambiguous short gaps behind a foreground box."""
    validate(line,tracks)
    spans=list(pieces(tracks,policy.gap))
    index=frame_index(tracks)
    trials=[]
    for tid,first in spans:
        last=first[-1][0]
        for other,second in spans:
            raw=second[0][0]
            if tid==other or not 1<=raw-last-1<=policy.gap:
                continue
            left=[row for row in first if last-row[0]<15]
            right=[row for row in second if row[0]-raw<15]
            if len(left)<8 or len(right)<8:
                continue
            a,b=model(left,line),model(right,line)
            if not a or not b or a[0]*b[0]<=0:
                continue
            # Both motion fits must independently cross within the gap.
            if not (last<a[1]<raw and last<b[1]<raw and abs(a[1]-b[1])<=3):
                continue
            height=min(a[4],b[4])
            if (max(a[2],b[2])>.08*height or abs(a[3]-b[3])>.10*height or
                    abs(a[4]-b[4])>.15*height or
                    min(abs(a[0]),abs(b[0]))<.65*max(abs(a[0]),abs(b[0]))):
                continue
            when=(a[1]+b[1])/2
            foot=(a[3]+b[3])/2+height
            t=(foot-line['y1'])/(line['y2']-line['y1'])
            if not .05<=t<=.95 or screen(index,{tid,other},line,when,foot)<2:
                continue
            # Still require an actual side change and C confirmation across the joined track.
            joined=[r[:4] for r in left+right]
            for i in (len(left)-1,len(left)):
                joined[i][2]=foot
            cand=next((c for c in base.candidates(joined,line)
                       if c[1][0][0]==raw and c[0][0][0]==last),None)
            e=base.decide(cand,tid,line,policy) if cand else None
            if not e:
                continue
            add=Addition(tid,other,e.direction,e.raw,e.frame,raw+14,e.y,round(t,6),'two_ids')
            if not conflict(add,existing,tracks):
                trials.append((add,last,a,b))
    # Ambiguity is grounds to abstain, not to choose the nearest timestamp.
    ids=[i for add,*_ in trials for i in (add.track,add.other)]
    accepted=[]
    records=[]
    for add,last,a,b in sorted(trials,key=lambda item:item[0].raw):
        if any(ids.count(i)!=1 for i in (add.track,add.other)) or conflict(add,accepted,tracks):
            continue
        accepted.append(add)
        records.append(dict(first=add.track,second=add.other,last=last,start=add.raw,
            missing=add.raw-last-1,intercept_a=round(a[1],3),intercept_b=round(b[1],3),
            speed_a=round(a[0],3),speed_b=round(b[0],3),height_a=round(a[4],2),
            height_b=round(b[4],2),frame=add.frame))
    return accepted,records
