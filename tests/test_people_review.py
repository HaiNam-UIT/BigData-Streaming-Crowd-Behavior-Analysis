import csv
from hashlib import sha256
import json

from fastapi.testclient import TestClient
import pytest

from annotation.people import create_app
from annotation.people_store import People, encode
from annotation.suggest_people import combine

KEY = "CAM01_t00010_f00010"
BOX = [0, 0, 960, 540]


@pytest.fixture()
def root(tmp_path):
    image = tmp_path/f"images/train/{KEY}.jpg"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"sample")
    row = dict(camera="CAM01", tick=10, frame=10, split="train",
               file=image.relative_to(tmp_path).as_posix(), sha256=sha256(b"sample").hexdigest())
    manifest = tmp_path/"manifest.csv"
    with manifest.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=row)
        writer.writeheader()
        writer.writerow(row)
    ai = tmp_path/"ai_drafts"
    drafts = ai/"labels"/"train"
    drafts.mkdir(parents=True)
    (drafts/(KEY+".txt")).write_text(encode([BOX]))
    (ai/"index.json").write_text(json.dumps(dict(
        manifest=sha256(manifest.read_bytes()).hexdigest(),
        proposals={KEY: [dict(xyxy=BOX, model="both", score=.9, check=False)]})))
    return tmp_path


def test_review_lifecycle(root):
    store = People(root)
    state, label = store.paths(KEY)
    client = TestClient(create_app(root), headers={"X-Plaza": "review"})
    url = "/api/items/"+KEY
    assert client.get("/api/items").json()[0]["status"] == "new"
    assert client.get("/api/image/"+KEY).content == b"sample"
    assert client.get("/api/items/bad").status_code == 404
    assert client.get(url).json()["boxes"] == [BOX]
    edit = dict(revision=0, boxes=[[10, 12, 89, 234]], reviewer="", note="test", status="draft")
    assert client.post(url, json=edit).json()["revision"] == 1
    assert not label.exists()
    assert client.post(url, json=edit).status_code == 409
    edit.update(revision=1, status="approved")
    assert client.post(url, json=edit).status_code == 422
    edit.update(reviewer="test")
    assert client.post(url, json=edit).json()["revision"] == 2
    assert label.read_text() == encode(edit["boxes"])
    assert client.get(url).json()["ai"][0]["xyxy"] == BOX
    edit.update(revision=2, status="flagged")
    assert client.post(url, json=edit).json()["status"] == "flagged"
    assert not label.exists() and state.exists()
    assert json.loads((state.parent/"history"/KEY/"2.json").read_text())["status"] == "approved"
    label.write_text("external change")
    assert client.get(url).status_code == 409
    assert client.get("/api/items").json()[0]["status"] == "conflict"


def test_protect_data(root):
    store = People(root)
    (root/store.rows[KEY]["file"]).write_bytes(b"changed")
    with pytest.raises(ValueError):
        store.save(KEY, 0, [BOX], "approved", "test", "")
    assert not store.paths(KEY)[1].exists()
    (root/"ai_drafts"/"labels"/"train"/(KEY+".txt")).write_text("")
    with pytest.raises(ValueError):
        People(root)


@pytest.mark.parametrize("bad", [[BOX, BOX], [[1,1,2,5]], [[0,0,2000,2000]],
                                 [[0,0,50,float("nan")]], [[1,2]], [[0,0,25,-2]]])
def test_invalid(bad):
    with pytest.raises(ValueError):
        encode(bad)


def test_normalization_and_fusion():
    assert encode([BOX]) == "0 0.250000000 0.250000000 0.500000000 0.500000000\n"
    proposals = combine([[*BOX,.8,0], [*BOX,.7,0], [1100,20,1200,100,.35,0]],
                        [[*BOX,.6,0], [1600,20,1700,100,.21,0]])
    assert len(proposals) == 2
    assert proposals[0]["check"] and proposals[0]["model"] == "yolo11s"
    assert proposals[1]["xyxy"] == BOX and not proposals[1]["check"]
