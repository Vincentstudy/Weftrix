"""模型连接测试接口：对 OpenAI 兼容端点做真实探测（本地假端点 + 不可达端点）。"""
from __future__ import annotations

import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI

PROBE_PORT = 18099


def _fake_openai_app() -> FastAPI:
    app = FastAPI()

    @app.get("/v1/models")
    def models() -> dict:
        return {"object": "list", "data": [{"id": "fake-7b", "object": "model"}]}

    @app.post("/v1/chat/completions")
    def chat() -> dict:
        return {"choices": [{"message": {"role": "assistant", "content": "ok"}}]}

    return app


@pytest.fixture(scope="module")
def fake_openai_server():
    config = uvicorn.Config(_fake_openai_app(), host="127.0.0.1", port=PROBE_PORT, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    time.sleep(1.5)
    yield f"http://127.0.0.1:{PROBE_PORT}/v1"
    server.should_exit = True
    thread.join(timeout=10)


def test_probe_unsaved_config_success(client, fake_openai_server):
    resp = client.post(
        "/api/models/test",
        json={
            "name": "probe",
            "provider": "custom",
            "model": "fake-7b",
            "base_url": fake_openai_server,
            "api_key": "sk-anything",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["model_found"] is True
    assert body["latency_ms"] > 0


def test_probe_unsaved_config_unreachable(client):
    resp = client.post(
        "/api/models/test",
        json={
            "name": "probe",
            "provider": "custom",
            "model": "x",
            "base_url": "http://127.0.0.1:9/v1",
            "api_key": "sk-x",
        },
    )
    body = resp.json()
    assert body["ok"] is False
    assert "detail" in body


def test_probe_saved_config(client, fake_openai_server):
    resp = client.post(
        "/api/models",
        json={
            "name": "probe-saved",
            "provider": "custom",
            "model": "fake-7b",
            "base_url": fake_openai_server,
            "api_key": "sk-anything",
        },
    )
    cfg_id = resp.json()["id"]
    resp = client.post(f"/api/models/{cfg_id}/test")
    assert resp.json()["ok"] is True
    client.delete(f"/api/models/{cfg_id}")


def test_probe_requires_auth(base_url, fake_openai_server):
    import httpx

    with httpx.Client(base_url=base_url, timeout=10) as anon:
        resp = anon.post(
            "/api/models/test",
            json={"name": "x", "model": "x", "base_url": fake_openai_server, "api_key": "k"},
        )
        assert resp.status_code == 401
