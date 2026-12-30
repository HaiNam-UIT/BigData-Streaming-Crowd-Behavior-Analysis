"""Regression checks for the separate, read-only Task 5 dashboard."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import shutil
import subprocess

import numpy as np
import pytest
from fastapi.testclient import TestClient

from dashboard import task5
from dashboard.task5_engine import DEFAULT, METHODS, Models, TARGETS, histories
from dashboard.task5_feed import Stream, replay


@pytest.fixture(scope="module")
def models():
    if not (DEFAULT / "verification.json").exists():
        pytest.skip("Needs the local Task 5 archive")
    return Models()


def test_full_windows_only_and_reset_on_gaps():
    def make_row(i):
        return dict(start_tick=i*100, last=i*100+99, source_ticks=100, valid_ticks=100,
                    occupancy=i, IN=0, OUT=0, FORWARD=4, REVERSE=5)
    rows = [make_row(i) for i in range(120, 142)]
    rows[12]["valid_ticks"] = 99
    rows[19]["source_ticks"] = 99
    windows = list(histories({"rows":rows}, replay=True))
    assert [r["start_tick"] for r, _ in windows] == [12500,13100,13800]
    assert [v[0] for v in windows[0][1]] == list(range(120,126))
    assert rows[6]["historySize"] == 1 and rows[12]["historySize"] == 0
    assert rows[19]["historySize"] == 0
    live = list(histories({"rows":rows[:12]}, replay=False, first=7))
    assert len(live) == 5 and all(r["segment"]=="live" for r, _ in live)


def test_replay_matches_frozen_benchmark(models):
    if not (task5.live.BASE / "count_uncertain/windows.csv").is_file():
        pytest.skip("Needs the local V7 observations")
    data = replay(models)
    cams = {c["name"]:c["rows"] for c in data["cameras"]}
    for rows in cams.values():
        assert all("predictions" not in rows[i] for i in (0,4,83,88,126,130,168,172,209))
    count = 0
    with (DEFAULT/"results/predictions.csv").open(encoding="utf-8-sig", newline="") as f:
        for record in csv.DictReader(f):
            if record["protocol"] != "v7":
                continue
            rows = cams[record["camera_id"]]
            i = int(record["target_start_tick"])//100
            minutes = record["minutes"]
            predicted = rows[i-1]["predictions"][minutes]
            col = TARGETS.index(record["target"])
            assert len(predicted)==9 and rows[i-1]["segment"]==record["split"]
            np.testing.assert_allclose([predicted[k][col] for k in METHODS],
                                       [float(record[k]) for k in METHODS], rtol=1e-6, atol=1e-6)
            target = rows[i:i+6*int(minutes)]
            actual = (sum(r["referenceFlow"] for r in target) if col
                      else np.mean([r["occupancy"] for r in target]))
            assert actual == pytest.approx(float(record["actual"]), abs=1e-6)
            count += 1
    assert count == 1554


def test_live_incremental_and_repeated_requests(models):
    source = task5.live.BASE / "gd62_task4_20261223_1433/size640/r1"
    if not (source/"current.json").is_file():
        pytest.skip("Needs the archived seven-camera live windows")
    meta = json.loads((source/"current.json").read_bytes())
    directory = source / meta["session"]
    stream = Stream(models)

    def snapshot(n):
        blocks = [json.loads((directory/f"worker/live/{t}.json").read_bytes())
                  for t in range(meta["start"], meta["start"]+n*100, 100)]
        return dict(session=meta["session"], cameras=[
            dict(name=c, rows=[b["rows"][c] for b in blocks]) for c in blocks[0]["rows"]
        ])

    for n in (5,6,8,8):
        data = stream.extend(snapshot(n), meta, directory)
        assert len(data["cameras"]) == 7
        for c in data["cameras"]:
            rows = c["rows"]
            assert len(rows) == n
            assert ("predictions" in rows[-1]) == (n>=6)
            for row in rows:
                assert row["referenceFlow"] == row["flow"]
            if n >= 6:
                assert sum(r["confirmed"][key] for r in rows[-6:] for key in ("FORWARD","REVERSE")) == rows[-1]["flow_confirmed_1m"]
        assert stream.counters.tick == meta["start"]+100*n
    batch = Stream(models).extend(snapshot(8),meta,directory)
    for original,incremental in zip(batch["cameras"],data["cameras"],strict=True):
        for a,b in zip(original["rows"][5:],incremental["rows"][5:],strict=True):
            for h in ("1","3","5"):
                np.testing.assert_allclose(list(a["predictions"][h].values()),
                                           list(b["predictions"][h].values()),atol=1e-5)


def test_page_has_no_paint_or_write_endpoints(monkeypatch):
    monkeypatch.setattr(task5, "Models", lambda _:None)
    monkeypatch.setattr(task5, "replay", lambda _:{"cameras":[]})
    monkeypatch.setattr(Stream, "read", lambda _:dict(session="test",phase="running",end=200))
    with TestClient(task5.create_app()) as client:
        for path in ("/","/stream"):
            body = client.get(path).text
            assert 'id="fc-chart"' in body and "/paint/" not in body
            assert all(key in body for key in METHODS)
        res = client.get("/live")
        assert res.json()["end"] == 200
        assert client.get("/live", headers={"If-None-Match":res.headers["etag"]}).status_code == 304
        assert client.post("/paint/test/200").status_code == 404
        assert client.post("/live").status_code == 405


@pytest.mark.skipif(not shutil.which("node"),reason="Needs Node to run browser calculations")
def test_browser_scoring_hides_future_and_excludes_missing_windows():
    script = (Path(task5.HERE)/"task5_panel.js").read_text(encoding="utf8")
    logic = script[script.index("function realized("):script.index("function plotForecast(")]
    checks = """
const assert=require('node:assert/strict');
const methods={gru:"GRU"},metricIndex=()=>1;
const rows=Array.from({length:7},(_,i)=>({segment:'test',source_ticks:100,valid_ticks:100,
   start_tick:i*100,last:i*100+99,referenceFlow:i,flow:55,occupancy:i*2}));
assert.equal(realized(rows,0,5,1,1),null);
assert.equal(realized(rows,0,6,1,1),21);
assert.equal(realized(rows,0,6,1,0),7);
rows[3].segment="val";
assert.equal(realized(rows,0,6,1,1),null);
rows[3].segment="test";
rows[4].valid_ticks=99;
assert.equal(realized(rows,0,6,1,0),null);
const out=scores([10,12,null].map(actual=>({actual,forecasts:{gru:[1,10]}})));
assert.equal(out.count,2);
assert.equal(out.stats.gru.mae,1);
assert.equal(out.stats.gru.rmse,Math.sqrt(2));
"""
    subprocess.run([shutil.which("node"), "-"], input=logic+checks, encoding="utf8", check=True,timeout=10)
