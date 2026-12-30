"""Exercise manual evidence checks on synthetic data only."""
from contextlib import closing
import json

import pytest
from annotation.plaza_review import server
from evaluation import rescore_manual as score
from evaluation.manual_forecast import grid, CAMS


def test_review_flags_use_elapsed_ticks_and_never_correct_answers(tmp_path):
    counts = {}
    labels = {}
    for i in range(7):
        counts["CAM01", i*100] = (200, 1, 0, 0)
    counts["CAM01",600] = (400,0,2,100)
    labels["CAM01",600] = dict(density_spike="no",gathering="yes",counterflow="no")
    initial = dict(labels["CAM01",600])
    flagged = score.audit({"CAM01": (50,0)}, counts, labels, tmp_path)
    assert flagged == {("CAM01",600)}
    row, = score.read(tmp_path/"34_consistency.csv")
    assert set(row["review"].split("|")) == set(score.FIELDS)
    assert row["required_gain"] == "2.0"
    assert labels["CAM01",600] == initial


@pytest.mark.parametrize('enough,recorded,expected', [(69,'yes','no'),(70,'yes','yes'),(90,'no','no')])
def test_rule_reference_preserves_inputs_and_requires_proximity_review(tmp_path, enough, recorded, expected):
    counts = {('CAM01',i*100):(200,1,0,enough) for i in range(6)}
    key = ('CAM01',600)
    counts[key]=(400,0,2,100)
    labels={key:dict(density_spike='no',gathering=recorded,counterflow='no')}
    original = dict(labels[key])
    result=score.rule_reference({'CAM01':(50,0)},counts,labels,tmp_path)
    assert result[key]==dict(density_spike='yes',gathering=expected,counterflow='yes')
    assert labels[key]==original
    score.write(tmp_path/'alert_flags.csv',[dict(camera_id='CAM01',start_tick=600,split='test',
        status='scored',isolated='True',rule_active='False',flag='True')])
    score.alerts(tmp_path,result,set(),tmp_path,normalized=True)
    rows=score.read(tmp_path/'34_alert_scores.csv')
    assert {r['scope'] for r in rows}=={'rule_normalized_not_independent'}
    assert len(rows)==24
    assert next(r for r in rows if r['camera_id']=='ALL' and r['method']=='union')['tp']=='1'
    labels[key]['gathering']='uncertain'
    with pytest.raises(ValueError, match='resolved labels'):
        score.rule_reference({'CAM01':(50,0)},counts,labels,tmp_path)


def test_uncertain_never_becomes_negative(tmp_path):
    alerts = {("CAM01",17400):dict(density_spike="no",gathering="uncertain",counterflow="no")}
    score.write(tmp_path/"alert_flags.csv", [dict(camera_id="CAM01",start_tick=17400,split="test",
                status="scored",isolated="True",rule_active="False",flag="False")])
    score.alerts(tmp_path, alerts, set(), tmp_path)
    assert all(r["n"]=="0" for r in score.read(tmp_path/"34_alert_scores.csv"))


def test_preliminary_model_export_is_not_a_human_reviewer():
    with pytest.raises(ValueError):
        server.text_name("automated_model_review")


def test_change_points_and_duplicate_crossing_times():
    row = server.forecast(dict(steps={"0":2,"20":3,"45":2,"70":4},hits=[[23,"F"],[23,"F"],[40,"R"]]))
    assert row["person_ticks"]==285 and row["forward"]==2 and row["reverse"]==1
    frames = score.expand(dict(entry=row["entry"],person_ticks="285"))
    assert len(frames)==100 and sum(frames)==285
    for bad in ["1:2","0:1,0:5","0:2,100:0"]:
        with pytest.raises(ValueError):
            score.expand(dict(entry=bad,person_ticks="285"))


def test_review_copy_preserves_user_and_source(tmp_path, monkeypatch):
    windows = {cam:list(grid([cam])) for cam in CAMS}
    meta = {cam:dict(area=50,windows=windows[cam]) for cam in CAMS}
    monkeypatch.setattr(server,"settings_for_review",lambda:meta)
    slots = {f"{m}/{cam}/{i}":r for m in server.MODES for cam in CAMS
             for i,r in enumerate(windows[cam]) if m=="forecast" or i>=25}
    monkeypatch.setattr(server,"SLOTS",slots)
    root=tmp_path/"original"
    db=server.Store(root)
    name="Test"
    uid=server.hashlib.sha256(name.casefold().encode()).hexdigest()
    records={}
    for key in slots:
        payload = dict(steps={"0":0},hits=[],done=True) if key.startswith("forecast/") else dict(
            density_spike="yes" if key=="alerts/CAM02/25" else "no",gathering="no",counterflow="no",done=True)
        records[key]=server.normalize(records,key,payload,name)
    with closing(db.connect()) as con,con:
        con.execute("insert into users values(?,?,?,?,?)",(uid,name,1,"alerts/CAM07/59",""))
        con.executemany("insert into labels values(?,?,?)",[(uid,k,json.dumps(v)) for k,v in records.items()])
    before=db.db.read_bytes()
    target=tmp_path/"review"
    server.prepare_review(root,target,name)
    copy=server.Store(target)
    state=copy.request("load",dict(name=name))
    assert state["last"]=="alerts/CAM02/25"
    assert state["review"]=={"alerts/CAM02/25":{"density_spike":"yes"}}
    assert sum(bool(r["done"]) for r in state["rows"].values())==664
    assert state["rows"][state["last"]]["density_spike"]==""
    with pytest.raises(ValueError):
        copy.request("load", dict(name="Different"))
    with pytest.raises(ValueError):
        server.prepare_review(root,target,name)
    item=dict(name=name,key=state["last"],nonce="a"*16,rev=0,row=dict(records[state["last"]],density_spike="no"))
    assert copy.request("save",item)["rev"]==1
    with pytest.raises(server.Conflict):
        copy.request("save",dict(item,nonce="b"*16))
    assert copy.request("export",dict(name=name,rev=1))["count"]==665
    assert db.db.read_bytes()==before
