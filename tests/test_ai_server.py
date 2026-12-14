import asyncio
from unittest.mock import Mock

import httpx
import numpy as np
import pytest
import yaml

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
