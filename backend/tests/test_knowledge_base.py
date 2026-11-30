"""知识库对接：配置读写与密钥掩码、三类适配器解析、内置插件与能力注册。"""
from __future__ import annotations

import pytest

from app.core import knowledge_base as kb
from app.core.platform_capabilities import CAPABILITIES, dispatch


@pytest.fixture(autouse=True)
def reset_kb_config():
    """每个用例使用干净的单例配置，避免影响其它测试。"""
    from app.database import SessionLocal
    from app.models import KnowledgeBaseConfig

    def _clear() -> None:
        with SessionLocal() as db:
            db.query(KnowledgeBaseConfig).delete()
            db.commit()

    _clear()
    yield
    _clear()


def _config(**overrides) -> dict:
    data = {
        "provider": "ragflow",
        "base_url": "http://kb.local/",
        "api_key": "ragflow-secret-1234",
        "dataset_id": "ds-1",
        "dataset_name": "运维知识库",
        "top_k": 5,
        "score_threshold": 0.0,
        "timeout_s": 10,
        "enabled": True,
    }
    data.update(overrides)
    return data


def test_config_defaults_and_masked_save(client):
    resp = client.get("/api/knowledge-base/config")
    assert resp.status_code == 200
    default = resp.json()
    assert default["provider"] in {"ragflow", "dify", "weknora"}
    assert default["has_api_key"] is False
    assert default["api_key"] == ""

    payload = {
        "enabled": True,
        "provider": "ragflow",
        "base_url": "http://kb.local/",
        "api_key": "ragflow-secret-1234",
        "dataset_id": "ds-1",
        "dataset_name": "运维知识库",
        "top_k": 6,
        "score_threshold": 0.3,
        "timeout_s": 15,
    }
    saved = client.put("/api/knowledge-base/config", json=payload)
    assert saved.status_code == 200, saved.text
    data = saved.json()
    assert data["api_key"] == "ragf****1234"
    assert data["has_api_key"] is True
    assert data["base_url"] == "http://kb.local"
    assert data["dataset_name"] == "运维知识库"

    # 回传掩码不会覆盖真实密钥
    payload["api_key"] = data["api_key"]
    again = client.put("/api/knowledge-base/config", json=payload)
    assert again.status_code == 200, again.text

    from app.database import SessionLocal
    from app.models import KnowledgeBaseConfig

    with SessionLocal() as db:
        stored = db.get(KnowledgeBaseConfig, "default")
        assert stored is not None
        assert stored.api_key == "ragflow-secret-1234"


def test_providers_catalog(client):
    resp = client.get("/api/knowledge-base/providers")
    assert resp.status_code == 200
    providers = {item["provider"]: item for item in resp.json()}
    assert {"ragflow", "dify", "weknora"} <= set(providers)
    assert providers["ragflow"]["label"] == "RAGFlow"
    assert "/api/v1" in providers["weknora"]["base_url_hint"]
    assert "/mcp/" in providers["weknora"]["base_url_hint"]


def test_builtin_plugin_and_capabilities(client):
    resp = client.get("/api/plugins")
    assert resp.status_code == 200
    plugin = next((p for p in resp.json() if p["key"] == "dsh-knowledge-base"), None)
    assert plugin is not None
    assert plugin["origin"] == "builtin"
    assert plugin["kind"] == "tool"
    assert {tool["name"] for tool in plugin["tools"]} >= {"kb_search", "kb_status"}

    assert {"kb_status", "kb_search", "kb_list_datasets"} <= set(CAPABILITIES)


def test_ragflow_adapter(monkeypatch):
    calls: list[tuple] = []

    def fake_request(method, url, *, provider, api_key, params=None, body=None, timeout=20.0):
        calls.append((method, url, params, body))
        if url.endswith("/api/v1/datasets"):
            return {
                "code": 0,
                "data": [
                    {
                        "id": "ds-1",
                        "name": "运维知识库",
                        "chunk_count": 79,
                        "document_count": 1,
                        "description": "高频故障速查",
                    }
                ],
            }
        return {
            "code": 0,
            "data": {
                "chunks": [
                    {
                        "content": "磁盘空间告警处理：先 du -sh 定位大目录，再清理日志",
                        "similarity": 0.86,
                        "document_keyword": "运维手册.md",
                    }
                ]
            },
        }

    monkeypatch.setattr(kb, "_request_json", fake_request)
    cfg = _config()

    datasets = kb.list_datasets(cfg)
    assert datasets[0]["id"] == "ds-1"
    assert datasets[0]["chunk_count"] == 79
    assert calls[0][1] == "http://kb.local/api/v1/datasets"

    hits = kb.search(cfg, "磁盘空间告警怎么处理")
    assert hits[0]["content"].startswith("磁盘空间告警处理")
    assert hits[0]["score"] == 0.86
    assert hits[0]["source"] == "运维手册.md"
    assert hits[0]["dataset"] == "运维知识库"
    assert hits[0]["citation"] == "知识库：运维知识库｜文档：运维手册.md"
    assert calls[1][1] == "http://kb.local/api/v1/retrieval"
    assert calls[1][3]["dataset_ids"] == ["ds-1"]
    assert calls[1][3]["page_size"] == 5


def test_ragflow_threshold_filters(monkeypatch):
    monkeypatch.setattr(
        kb,
        "_request_json",
        lambda *a, **kw: {
            "code": 0,
            "data": {"chunks": [{"content": "低相关片段", "similarity": 0.2}]},
        },
    )
    hits = kb.search(_config(score_threshold=0.5), "磁盘告警")
    assert hits == []


def test_dify_adapter(monkeypatch):
    def fake_request(method, url, *, provider, api_key, params=None, body=None, timeout=20.0):
        if method == "GET":
            return {
                "data": [
                    {"id": "dify-ds", "name": "运维知识库", "document_count": 3, "word_count": 1200}
                ]
            }
        return {
            "records": [
                {
                    "segment": {
                        "content": "告警分级：P0 立即响应",
                        "document": {"name": "告警规范.pdf"},
                    },
                    "score": 0.72,
                }
            ]
        }

    monkeypatch.setattr(kb, "_request_json", fake_request)
    cfg = _config(provider="dify", base_url="http://dify.local/v1", dataset_id="dify-ds")
    datasets = kb.list_datasets(cfg)
    assert datasets[0]["name"] == "运维知识库"
    hits = kb.search(cfg, "告警分级")
    assert hits[0]["source"] == "告警规范.pdf"
    assert hits[0]["citation"] == "知识库：运维知识库｜文档：告警规范.pdf"
    assert hits[0]["score"] == 0.72


def test_weknora_adapter(monkeypatch):
    assert kb._headers("weknora", "secret")["X-API-Key"] == "secret"

    def fake_request(method, url, *, provider, api_key, params=None, body=None, timeout=20.0):
        if method == "GET":
            return {
                "success": True,
                "data": [{"id": "kb-1", "name": "运维知识库", "knowledge_count": 8}],
                "total": 1,
            }
        assert url.endswith("/knowledge-bases/kb-1/hybrid-search")
        return {
            "success": True,
            "data": [
                {
                    "content": "CPU 使用率过高时先看 top 与负载",
                    "score": 0.66,
                    "knowledge_title": "巡检手册.md",
                }
            ],
        }

    monkeypatch.setattr(kb, "_request_json", fake_request)
    cfg = _config(provider="weknora", base_url="http://weknora.local/api/v1", dataset_id="kb-1")
    datasets = kb.list_datasets(cfg)
    assert datasets[0]["document_count"] == 8
    hits = kb.search(cfg, "CPU 使用率高怎么办")
    assert hits[0]["source"] == "巡检手册.md"
    assert hits[0]["citation"] == "知识库：运维知识库｜文档：巡检手册.md"
    assert hits[0]["score"] == 0.66


def test_search_requires_dataset():
    with pytest.raises(kb.KnowledgeBaseError, match="尚未选择知识库"):
        kb.search(_config(dataset_id=""), "test")


def test_capability_reports_disabled():
    text = dispatch("kb_status", {})
    assert "尚未配置知识库" in text or "未启用" in text
    with pytest.raises(ValueError):
        dispatch("kb_search", {"question": "磁盘告警"})


def test_third_party_kb_crud_and_secret(client):
    """第三方连接：列表只回显掩码，显式查看才返回明文，更新留空沿用旧密钥。"""
    payload = {
        "name": "编排测试库",
        "enabled": True,
        "provider": "dify",
        "base_url": "http://127.0.0.1:9/v1",
        "api_key": "secret-key-abcdef",
        "dataset_id": "ds-1",
        "dataset_name": "数据集A",
        "top_k": 4,
        "score_threshold": 0.2,
        "timeout_s": 10,
    }
    created = client.post("/api/knowledge-base/third-party", json=payload)
    assert created.status_code == 201, created.text
    row = created.json()
    assert row["api_key"] == "secr****cdef"
    assert row["has_api_key"] is True

    listed = client.get("/api/knowledge-base/third-party").json()
    assert all("secret-key" not in item["api_key"] for item in listed)

    secret = client.get(f"/api/knowledge-base/third-party/{row['id']}/secret")
    assert secret.status_code == 200
    assert secret.json()["api_key"] == "secret-key-abcdef"

    payload.update({"api_key": "", "enabled": False})
    updated = client.put(f"/api/knowledge-base/third-party/{row['id']}", json=payload)
    assert updated.status_code == 200, updated.text
    assert updated.json()["enabled"] is False
    assert (
        client.get(f"/api/knowledge-base/third-party/{row['id']}/secret").json()["api_key"]
        == "secret-key-abcdef"
    )

    assert client.delete(f"/api/knowledge-base/third-party/{row['id']}").status_code == 204

