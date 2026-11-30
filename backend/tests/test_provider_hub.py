"""第三方厂商接入测试：厂商目录、一键接入落库。"""
from __future__ import annotations

from app.core.provider_hub import PROVIDERS, list_providers


def test_list_provider_options(client):
    resp = client.get("/api/models/providers")
    assert resp.status_code == 200, resp.text
    options = {item["provider"]: item for item in resp.json()}
    assert options["openai"]["label"] == "OpenAI"
    assert options["deepseek-official"]["base_url"].startswith("https://api.deepseek.com")
    assert options["dashscope"]["base_url"] == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert options["zhipu"]["base_url"] == "https://open.bigmodel.cn/api/paas/v4"


def test_provider_catalog_has_models():
    catalog = list_providers()
    assert len(catalog) == len(PROVIDERS)
    for item in catalog:
        assert item["label"], item["provider"]
        assert item["base_url"].startswith("https://"), item["provider"]
        assert item["models"], item["provider"]
    by_key = {item["provider"]: item for item in catalog}
    assert "deepseek-chat" in by_key["deepseek-official"]["models"]
    assert "MiniMax-M3" in by_key["minimax"]["models"]
    assert "glm-4-plus" in by_key["zhipu"]["models"]


def test_connect_creates_and_updates_config(client):
    payload = {
        "api_key": "sk-test-key-123456",
        "provider": "siliconflow",
        "model": "deepseek-ai/DeepSeek-V3",
        "name": "SiliconFlow 接入测试",
    }
    first = client.post("/api/models/providers/connect", json=payload)
    assert first.status_code == 201, first.text
    cfg = first.json()
    assert cfg["base_url"] == "https://api.siliconflow.cn/v1"
    assert cfg["provider"] == "siliconflow"

    # 同厂商同模型再次接入：复用同一条记录，仅更新密钥
    second = client.post(
        "/api/models/providers/connect",
        json={**payload, "api_key": "sk-test-key-999999"},
    )
    assert second.status_code == 201
    assert second.json()["id"] == cfg["id"]

    listed = client.get("/api/models").json()
    matched = [m for m in listed if m["id"] == cfg["id"]]
    assert matched and matched[0]["api_key"] == "sk-test-key-999999"


def test_connect_rejects_unknown_provider(client):
    resp = client.post(
        "/api/models/providers/connect",
        json={"api_key": "sk-test-key-123456", "provider": "unknown", "model": "x"},
    )
    assert resp.status_code == 400
