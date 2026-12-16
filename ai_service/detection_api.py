"""Multipart transport for stateless person detection."""

from concurrent.futures import wait
from datetime import datetime
from time import perf_counter
from typing import Annotated

import numpy as np
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from PIL import Image
from PIL.JpegImagePlugin import JpegImageFile
from PIL.PngImagePlugin import PngImageFile
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, field_validator

router = APIRouter()
MAX_BATCH = 8
MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 4096 * 2160


class FrameMeta(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    camera_id: str = Field(pattern=r"^CAM[0-9]{2,3}$")
    frame_id: int = Field(ge=0)
    timestamp: str = Field(max_length=64)

    @field_validator("timestamp")
    @classmethod
    def check_timestamp(cls, value: str) -> str:
        if datetime.fromisoformat(value).tzinfo is None:
            raise ValueError("timestamp phải có múi giờ")
        return value


class Person(BaseModel):
    xyxy: tuple[float, float, float, float]
    confidence: float


class FrameResult(FrameMeta):
    width: int
    height: int
    detections: list[Person]


batch_metadata = TypeAdapter(Annotated[list[FrameMeta], Field(min_length=1, max_length=MAX_BATCH)])


def decode(upload: UploadFile, index: int) -> np.ndarray:
    if upload.size is None or upload.size > MAX_BYTES:
        raise HTTPException(413, f"Ảnh {index} vượt 8 MiB")
    try:
        # Ultralytics patches Image.open to try installing HEIF support on
        # unidentified input. Use only the two accepted decoders directly.
        signature = upload.file.read(8)
        upload.file.seek(0)
        if signature.startswith(b"\xff\xd8\xff"):
            decoder = JpegImageFile
        elif signature == b"\x89PNG\r\n\x1a\n":
            decoder = PngImageFile
        else:
            raise ValueError("Unknown format")
        with decoder(upload.file) as image:
            if image.width * image.height > MAX_PIXELS:
                raise HTTPException(413, f"Ảnh {index} vượt {MAX_PIXELS} pixel")
            if getattr(image, "is_animated", False):
                raise HTTPException(422, f"Ảnh {index} phải là ảnh tĩnh")
            bgr = image.convert("RGB").tobytes("raw", "BGR")
            return np.frombuffer(bgr, dtype=np.uint8).reshape(image.height, image.width, 3)
    except Image.DecompressionBombError as exc:
        raise HTTPException(413, f"Ảnh {index} quá lớn") from exc
    except (OSError, ValueError, SyntaxError) as exc:
        raise HTTPException(422, f"Ảnh {index} bị lỗi hoặc không phải JPEG/PNG") from exc


def infer(request: Request, uploads: list[UploadFile], metadata: str, *, batch: bool) -> list[FrameResult]:
    state = request.app.state
    if getattr(state, "detector", None) is None:
        raise HTTPException(503, "Detector chưa sẵn sàng")
    if len(uploads) > MAX_BATCH:
        raise HTTPException(413, f"Tối đa {MAX_BATCH} ảnh mỗi batch")
    try:
        items = batch_metadata.validate_json(metadata) if batch else [FrameMeta.model_validate_json(metadata)]
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_input=False, include_context=False, include_url=False)) from exc
    if len(items) != len(uploads):
        raise HTTPException(422, "Số metadata phải bằng số ảnh")

    # Sync endpoints run in a thread pool. Serialize access to the shared YOLO
    # predictor and bound decoded memory to one request per worker.
    timing = request.state.timing
    with state.metrics.acquire(state.inference_lock, timing):
        start = perf_counter()
        if len(uploads) == 1:
            frames = [decode(uploads[0], 0)]
        else:
            jobs = [state.decode_pool.submit(decode, upload, i) for i, upload in enumerate(uploads)]
            # Keep all files open until every decoder has finished, including on errors.
            wait(jobs)
            frames = [job.result() for job in jobs]
        decoded = perf_counter()
        timing["decode"] = (decoded - start) * 1000
        if batch:
            groups = state.detector.detect_batch(frames)
        else:
            groups = [state.detector.detect(frames[0], camera_id=items[0].camera_id)]
        timing["infer"] = (perf_counter() - decoded) * 1000
        timing["frames"] = len(frames)
    return [
        FrameResult(
            **item.model_dump(), width=frame.shape[1], height=frame.shape[0],
            detections=[Person(xyxy=d.xyxy, confidence=d.confidence) for d in detections],
        )
        for item, frame, detections in zip(items, frames, groups, strict=True)
    ]


_EXAMPLE = '{"camera_id":"CAM01","frame_id":1580,"timestamp":"1970-01-01T00:02:38Z"}'


@router.post("/detect")
def detect(
    request: Request,
    image: Annotated[UploadFile, File(description="JPEG hoặc PNG")],
    metadata: Annotated[str, Form(description="JSON của một frame", examples=[_EXAMPLE])],
) -> FrameResult:
    """Phát hiện người và trả tọa độ pixel theo ảnh gửi lên."""
    return infer(request, [image], metadata, batch=False)[0]


@router.post("/detect/batch")
def detect_batch(
    request: Request,
    images: Annotated[list[UploadFile], File(description="1–8 ảnh JPEG hoặc PNG")],
    metadata: Annotated[str, Form(description="Mảng JSON cùng thứ tự với ảnh", examples=["[" + _EXAMPLE + "]"])],
) -> list[FrameResult]:
    """Trả kết quả theo thứ tự đầu vào. Từ chối cả batch nếu một ảnh lỗi."""
    return infer(request, images, metadata, batch=True)
