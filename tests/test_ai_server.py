import asyncio
from io import BytesIO
import json
from unittest.mock import Mock

import httpx
import numpy as np
import pytest
import yaml
from PIL import Image

from ai_service.detector import Detection

from ai_service import server


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.delenv("YOLO_DEVICE", raising=False)
    (tmp_path / "demo.pt").touch()
    path = tmp_path / "server.yaml"
    path.write_text(yaml.safe_dump({
        "paths": {"model_path": str(tmp_path / "demo.pt")},
        "detection": {"device": "cpu", "imgsz": 512},
        "tracking": {"enabled": True},
    }), encoding="utf-8")
    return path


@pytest.fixture
def factory(monkeypatch):
    factory = Mock()
    factory.return_value = Mock(model_device="cpu", model_name="demo.pt", imgsz=512)
    monkeypatch.setattr(server, "PersonDetector", factory)
    return factory


def test_health_only_after_warmup_and_no_model_reload(config, factory):
    app = server.create_app(config)
    factory.assert_not_called()

    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.get("/health")).status_code == 503
            async with app.router.lifespan_context(app):
                for _ in range(4):
                    response = await client.get("/health")
                    assert response.status_code == 200
                    assert response.json() == {
                        "status": "ok", "model": "demo.pt", "device": "cpu", "imgsz": 512
                    }
                assert app.state.detector is factory.return_value
                factory.assert_called_once()
                assert factory.call_args.kwargs == {}
                assert factory.call_args.args[0]["detection"]["device"] == "cpu"
                warmup = factory.return_value.detect
                warmup.assert_called_once()
                frame, = warmup.call_args.args
                assert frame.shape == (540, 960, 3) and frame.dtype == np.uint8
                assert warmup.call_args.kwargs == {"camera_id": "warmup"}
            assert app.state.detector is None
            assert (await client.get("/health")).status_code == 503

    asyncio.run(run())


@pytest.mark.parametrize("value, device", [
    ("auto", "auto"), ("0", "0"), ("cuda", "0"), ("CUDA:1", "1"), ("cpu", "cpu"),
])
def test_device_override(config, factory, monkeypatch, value, device):
    monkeypatch.setenv("YOLO_DEVICE", value)
    server.load_detector(config)
    cfg, = factory.call_args.args
    assert cfg["detection"]["device"] == device
    assert cfg["detection"]["model"] == "demo.pt"


def test_invalid_device_fails_before_model_load(config, factory, monkeypatch):
    monkeypatch.setenv("YOLO_DEVICE", "cuda:bad")
    with pytest.raises(ValueError, match="YOLO_DEVICE"):
        server.load_detector(config)
    factory.assert_not_called()


def test_missing_weights_do_not_trigger_download(config, factory):
    config.write_text("paths: {model_path: missing-weights-for-test.pt}", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="missing-weights-for-test.pt"):
        server.load_detector(config)
    factory.assert_not_called()


def test_failed_inference_prevents_startup(config, factory):
    app = server.create_app(config)
    factory.return_value.detect.side_effect = RuntimeError("warmup failed")

    async def run():
        with pytest.raises(RuntimeError, match="warmup failed"):
            async with app.router.lifespan_context(app):
                pytest.fail("Service started without a usable detector")
        assert getattr(app.state, "health", None) is None
        assert getattr(app.state, "detector", None) is None

    asyncio.run(run())


META = {"camera_id": "CAM01", "frame_id": 12, "timestamp": "1970-01-01T00:00:01.200Z"}


def picture(color="black", fmt="PNG"):
    data = BytesIO()
    Image.new("RGB", (24, 12), color).save(data, format=fmt)
    return data.getvalue()


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def api(config, factory):
    app = server.create_app(config)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            detector = factory.return_value
            detector.reset_mock()
            yield client, detector


@pytest.mark.anyio
async def test_image_and_empty_scene(api):
    client, detector = api
    detector.detect.return_value = []
    result = await client.post("/detect", files={"image": picture(fmt="JPEG")},
                         data={"metadata": json.dumps(META)})
    assert result.status_code == 200
    assert result.json() == {**META, "width": 24, "height": 12, "detections": []}
    detector.detect.assert_called_once()
    assert detector.detect.call_args.kwargs == {"camera_id": "CAM01"}


@pytest.mark.anyio
async def test_mixed_cameras_one_batch_with_empty_scene(api):
    client, detector = api
    detector.detect_batch.return_value = [[Detection((1, 2, 3, 4), .95)], []]
    metas = [{**META, "camera_id": "CAM07"}, META]
    response = await client.post("/detect/batch", data={"metadata": json.dumps(metas)},
                           files=[("images", picture("red")), ("images", picture())])
    assert response.status_code == 200
    first, second = response.json()
    assert first == {**metas[0], "width": 24, "height": 12,
                     "detections": [{"xyxy": [1, 2, 3, 4], "confidence": .95}]}
    assert second == {**META, "width": 24, "height": 12, "detections": []}
    detector.detect_batch.assert_called_once()
    assert detector.detect_batch.call_args.args[0][0][0, 0].tolist() == [0, 0, 255]
    detector.detect.assert_not_called()


@pytest.mark.parametrize("invalid", [
    "not JSON", {}, {**META, "timestamp": "2026-12-14T02:00:00"},
    {**META, "camera_id": "invalid"}, {**META, "frame_id": -1}, {**META, "frame_id": True},
])
@pytest.mark.anyio
async def test_invalid_metadata_rejected(api, invalid):
    client, detector = api
    response = await client.post("/detect", files={"image": picture()},
                           data={"metadata": json.dumps(invalid)})
    assert response.status_code == 422
    detector.detect.assert_not_called()


@pytest.mark.parametrize("files,count,status", [
    ([picture(), b"bad image"], 2, 422), ([picture()], 2, 422),
    ([picture()], 0, 422), ([picture()] * 9, 9, 413), ([b""], 1, 422),
    ([b"\xff\xd8\xff"], 1, 422), ([picture()[:20]], 1, 422),
])
@pytest.mark.anyio
async def test_invalid_batch_does_not_infer(api, files, count, status):
    client, detector = api
    response = await client.post("/detect/batch", files=[("images", f) for f in files],
                           data={"metadata": json.dumps([META] * count)})
    assert response.status_code == status
    detector.detect_batch.assert_not_called()


@pytest.mark.parametrize("limit", ["MAX_BYTES", "MAX_PIXELS"])
@pytest.mark.anyio
async def test_oversized_image_rejected_before_inference(api, monkeypatch, limit):
    from ai_service import detection_api

    client, detector = api
    monkeypatch.setattr(detection_api, limit, 8)
    response = await client.post("/detect", files={"image": picture()},
                           data={"metadata": json.dumps(META)})
    assert response.status_code == 413
    detector.detect.assert_not_called()


@pytest.mark.anyio
async def test_metrics_record_frames_errors_and_server_timing(api):
    client, detector = api
    detector.detect_batch.return_value = [[], []]
    assert (await client.get("/metrics")).json()["frames_total"] == 0
    good = await client.post("/detect/batch", files=[("images", picture())] * 2,
                             data={"metadata": json.dumps([META, META])})
    assert good.status_code == 200
    assert good.headers["x-requests-ahead"] == "0"
    for key in ["queue", "decode", "infer", "server"]:
        assert key + ";dur=" in good.headers["server-timing"]
    bad = await client.post("/detect", files={"image": b"bad"}, data={"metadata": json.dumps(META)})
    assert bad.status_code == 422
    assert (await client.post("/detect")).status_code == 422
    stats = (await client.get("/metrics")).json()
    assert stats["requests_by_status"] == {"200": 1, "422": 2}
    assert stats["frames_total"] == 2 and stats["recent_requests"] == 1
    assert stats["waiting"] == stats["busy"] == 0
    assert stats["latency_ms"]["server"]["p95"] >= stats["latency_ms"]["decode"]["p50"] >= 0
