"""Run the local person-box review tool from the repository root."""
import argparse
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict
from starlette.middleware.trustedhost import TrustedHostMiddleware

from annotation.people_store import Conflict, People
from annotation.suggest_people import DEFAULT


class Edit(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    revision: int
    boxes: list[list[float]]
    status: str
    reviewer: str
    note: str


def create_app(root=DEFAULT):
    store = People(root)
    app = FastAPI(openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.exception_handler(Conflict)
    async def conflict(_, exc):
        return JSONResponse({"detail": str(exc)}, 409)

    @app.exception_handler(ValueError)
    async def invalid(_, exc):
        return JSONResponse({"detail": str(exc)}, 422)

    @app.exception_handler(FileNotFoundError)
    async def missing(_, exc):
        return JSONResponse({"detail": "Thiếu tệp ảnh hoặc bản lưu."}, 404)

    def validate(key):
        if key not in store.rows:
            raise HTTPException(404, "Không có ảnh này trong bộ dữ liệu.")

    @app.get("/")
    def home():
        return FileResponse(Path(__file__).with_name("people.html"))

    @app.get("/api/items")
    def items():
        return store.listing()

    @app.get("/api/items/{key}")
    def item(key: str):
        validate(key)
        with store.lock:
            return dict(**store.current(key), ai=store.ai[key])

    @app.get("/api/image/{key}")
    def image(key: str):
        validate(key)
        return Response(store.image(key), media_type="image/jpeg",
                        headers={"Cache-Control": "private, max-age=3600"})

    @app.post("/api/items/{key}")
    def save(key: str, edit: Edit, x_plaza: str = Header()):
        validate(key)
        if x_plaza != "review":
            raise HTTPException(403)
        return store.save(key, **edit.model_dump())

    @app.get("/{asset}")
    def files(asset: str):
        if asset not in ("people.css", "people.js"):
            raise HTTPException(404)
        return FileResponse(Path(__file__).with_name(asset))

    return app


if __name__ == "__main__":
    import uvicorn
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT)
    parser.add_argument("--port", type=int, default=8510)
    args = parser.parse_args()
    uvicorn.run(create_app(args.root), host="127.0.0.1", port=args.port)
