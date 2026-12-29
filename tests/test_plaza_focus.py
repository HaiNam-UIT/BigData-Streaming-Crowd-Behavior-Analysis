from types import SimpleNamespace

from ai_service.virtual_line import VirtualLine
from workers.plaza_e import Hit, TARGET
from workers.plaza_focus import DetailFlow, DetailGPU, OFFSET


def branch():
    return DetailFlow([VirtualLine(TARGET,"CAM07",433,67,432,425,line_type="flow")])


def hit(t=30,track=OFFSET+1,mode="D"):
    return Hit(TARGET,track,"FORWARD",t-2,t,433,92,mode)


def sample(x,foot,i=1):
    return dict(track_id=OFFSET+i,bbox_xyxy=[x-10,20,x+10,foot],bottom_center_xy=[x,foot],confidence=.8)


def empty():
    return SimpleNamespace(check_endpoint=set(),check_join={})


def test_missing_camera_has_no_auxiliary_image():
    worker=DetailGPU.__new__(DetailGPU)
    assert worker.boxes(([{"camera_id":"CAM01"}],[None],0)) is None


def test_duplicate_full_view_and_pending_confirmation_veto():
    obj=branch()
    obj.main=[hit(27,9)]
    assert obj.select(hit(),empty())=="main_match"
    obj.main=[]
    state=empty()
    state.check_endpoint={31}
    assert obj.select(hit(),state)=="pending_main"


def test_ambiguous_second_id_veto():
    obj=branch()
    for t in range(12,44):
        for k in (1,2):
            obj.crop.observe(t,sample(430,95,k))
    obj.accepted.append(hit(25,OFFSET+2))
    assert obj.select(hit(),empty())=="ambiguous"


def test_uncovered_or_outside_foot_cannot_create_extra_hit():
    obj=branch()
    for t in range(19,38):
        obj.crop.observe(t,sample(433+(28-t)*5,80 if t in (27,28,29) else 92))
    assert obj.evidence(hit())=="no_cover"
    for t in (27,28,29):
        obj.crop.observe(t,sample(433,135,2))
    assert obj.evidence(hit())=="eligible"
    assert obj.evidence(hit(mode="two_ids"))=="outside"
    assert obj.evidence(Hit(TARGET,OFFSET+1,"FORWARD",28,30,433,210,"D"))=="outside"


def test_original_has_priority_until_final_decision():
    for with_main in (True,False):
        obj=branch()
        obj.wait.append(hit())
        for t in range(30,49):
            assert obj.update(t,[],empty(),[])==[]
        added=obj.update(49,[],empty(),[hit(32,12)] if with_main else [])
        assert len(added)==int(not with_main)
        assert not obj.wait
        if added:
            assert added[0].mode=="focus" and added[0].frame==30
        assert not obj.update(50,[],empty(),[],True)
