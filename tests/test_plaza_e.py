from types import SimpleNamespace
from datetime import datetime, timezone

import pytest
from ai_service.virtual_line import LineCountingConfig, VirtualLine, Zone
from streaming.contracts import encode_event
from workers.camera_events import CameraEvents
from workers.plaza_e import PlazaE


def test_e_boundary_late_and_flow_no_double_count():
    lines = [VirtualLine("L","CAM01",50,0,50,100,zone_id="Z"),
             VirtualLine("F","CAM01",50,0,50,100,line_type="flow")]
    clock = SimpleNamespace(epoch=datetime(1970,1,1,tzinfo=timezone.utc),fps=10,
                            source_frame=lambda t: t+11 if t!=5 else None)
    source = SimpleNamespace(camera_id="CAM01",zone_id="Z",clock=clock)
    session = dict(site_id="P",session_id="test",start_tick=0,stop_tick=32)
    zone = Zone("Z","CAM01",((0,0),(0,100),(50,100),(50,0)))
    cam = CameraEvents(source,session,zone,lines,LineCountingConfig(fps=10),1,1,30,counter="E")
    events,windows=[],[]
    for t in range(32):
        x = 80-5*t if t<14 else 10
        tr = dict(track_id=1,bottom_center_xy=[x,50],bbox_xyxy=[x-4,20,x+4,50],confidence=.9)
        row=dict(site_id="P",session_id="test",camera_id="CAM01",tick=t,frame_id=clock.source_frame(t),
                 frame_status="missing" if t==5 else "available",detection_count=None if t==5 else 1,
                 tracks=[] if t==5 else [tr],timestamp=cam.stamp(t))
        for topic,record in cam.update(row):
            encode_event(topic,record)
            if topic=="zone-crossings":
                assert record["timestamp"]==cam.stamp(record["frame_id"]-11)
                assert record["frame_id"]-11 <= t
                events.append(record)
            if topic=="zone-state":
                windows.append(record)
    assert sorted(r["direction"] for r in events)==["FORWARD","IN"]
    assert sum(w["inflow"] for w in windows)==1
    assert windows[(events[0]["frame_id"]-11)//10]["inflow"]==1
    assert not cam.windows and len(windows)==4


def test_e_session_close_and_eviction():
    with pytest.raises(ValueError):
        PlazaE([],25)
    worker=PlazaE([],10)
    worker.update(0,[dict(track_id=1,bottom_center_xy=[3,10],bbox_xyxy=[0,1,6,10],confidence=.8)])
    with pytest.raises(ValueError):
        worker.update(2,[])
    for t in range(1,61):
        assert not worker.update(t,[],t==60)
    assert not worker.tracks
    with pytest.raises(ValueError):
        worker.update(61,[])


def test_e_no_event_on_discontinuous_jump():
    worker=PlazaE([VirtualLine("L","CAM01",50,0,50,100,zone_id="Z")],10)
    for t in range(40):
        x=70 if t<5 else 30
        tracks=[] if 5<=t<12 else [dict(track_id=1,bottom_center_xy=[x,50],
                                          bbox_xyxy=[x-4,20,x+4,50],confidence=.9)]
        assert not worker.update(t,tracks,t==39)
