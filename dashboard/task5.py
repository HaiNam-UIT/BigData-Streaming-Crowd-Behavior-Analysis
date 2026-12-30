"""Independent local Plaza Monitor with Task 5 forecasts. Does not publish to GD6.2."""
from __future__ import annotations

import argparse
from contextlib import asynccontextmanager
import json
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from psycopg import Error as DatabaseError
import uvicorn

from dashboard import live
from dashboard.frames import PREVIEWS
from dashboard.task5_engine import DEFAULT, Models
from dashboard.task5_feed import Stream, replay

HERE = Path(__file__).resolve().parent
LOGGER = logging.getLogger("uvicorn.error")


def insert(source, marker, new):
    if source.count(marker)!=1:
        raise ValueError("Incompatible Plaza dashboard template")
    return source.replace(marker,new,1)


def page(payload):
    def text(filename):
        return (HERE/filename).read_text(encoding="utf8")
    html = text("plaza.html")
    html = insert(html, "<title>Plaza 01 · Giám sát quảng trường</title>",
                  "<title>Plaza Monitor · Dự báo</title>")
    html = insert(html, '<button data-tab="cams">',
                  '<button data-tab="predict">Dự báo</button><button data-tab="cams">')
    html = insert(html, '<div id="home">', text("task5_panel.html")+'<div id="home">')
    html = insert(html, '</header>', '<a id="sourceLink" class="outline" href="/">Phát lại V7</a></header>')
    html = insert(html, '<div id="forecast"></div>',
                  '<div id="forecast"></div><button id="openPredict" class="link" data-tab="predict">So sánh mô hình →</button>')
    # Reuse the display functions and replay controls. The original live boot code
    # sends GD6.2 paint measurements, which this read-only viewer must never send.
    base, separator, _ = text("plaza.js").partition("async function refresh(){")
    if not separator or "/paint/" in base:
        raise ValueError("Cannot isolate live reader")
    base = insert(base, 'Object.entries({home:', 'Object.entries({predict:"Dự báo đám đông",home:')
    base = insert(base, 'else if(page==="cams")wall();else log();',
                  'else if(page==="predict")renderPrediction();else if(page==="cams")wall();else log();')
    base = insert(base, 'if(d.min){horizon=Number(d.min);chart()}',
                  'if(d.min){horizon=Number(d.min);page==="predict"?renderPrediction():chart()}')
    base = insert(base, 'page=name;', 'page=name;$("export").disabled=false;')
    html = insert(html, "/*STYLE*/", text("plaza.css")+"\n"+text("task5_panel.css"))
    html = insert(html, "/*APP*/", base+"\n"+text("task5_panel.js"))
    return insert(html, "/*SESSION*/", json.dumps(payload, allow_nan=False, separators=(",",":")).replace("<",r"\u003c"))


def create_app(models_dir=DEFAULT):
    @asynccontextmanager
    async def lifespan(app):
        models = Models(models_dir)
        app.state.stream = Stream(models)
        app.state.replay = page(replay(models))
        app.state.follow = page(None)
        yield

    app = FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
    app.add_middleware(GZipMiddleware,minimum_size=2048)
    if PREVIEWS.is_dir():
        app.mount("/app/static/plaza", StaticFiles(directory=PREVIEWS), name="plaza")
    app.add_api_route("/image/{session}/{cam}/{tick}",live.image,methods=["GET"])

    @app.get("/",response_class=HTMLResponse)
    def index():
        return app.state.replay

    @app.get("/stream",response_class=HTMLResponse)
    def stream():
        return app.state.follow

    @app.get("/live")
    def current(request: Request):
        try:
            data = app.state.stream.read()
        except DatabaseError as exc:
            raise HTTPException(503,"Chưa kết nối được PostgreSQL") from exc
        except (ValueError, FileNotFoundError, KeyError) as exc:
            LOGGER.warning("Live window is not ready: %s",exc)
            raise HTTPException(409,"Đang chờ dữ liệu đồng bộ") from exc
        etag = f'"{data["session"]}-{data["phase"]}-{data["end"]}"'
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304,headers={"ETag":etag})
        return Response(json.dumps(data,allow_nan=False,separators=(",",":")),media_type="application/json",
                        headers={"ETag":etag,"Cache-Control":"no-store"})

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8525)
    parser.add_argument("--models",type=Path,default=DEFAULT)
    parser.add_argument("--live-root",type=Path,default=live.CURRENT.parent)
    args = parser.parse_args()
    source = args.live_root.resolve()
    if not source.is_relative_to(live.BASE.resolve()):
        parser.error("Use the folder containing current.json under artifacts/runs")
    # This process only reads the selected session pointer. No change to the old service.
    live.CURRENT = source/"current.json"
    uvicorn.run(create_app(args.models.resolve()),host="127.0.0.1",port=args.port,access_log=False)


if __name__ == "__main__":
    main()
