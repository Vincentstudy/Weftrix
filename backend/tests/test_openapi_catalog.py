"""开放平台 API 目录测试：汇总全部接口、分组与鉴权标记。"""
from __future__ import annotations


def test_catalog_lists_all_api_endpoints(client):
    resp = client.get("/api/openapi/catalog")
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert data["total"] > 0
    assert data["base_path"] == "/api"
    assert data["groups"], "接口目录不能为空"

    endpoints = {
        (endpoint["method"], endpoint["path"]): endpoint
        for group in data["groups"]
        for endpoint in group["endpoints"]
    }
    assert ("POST", "/api/sessions") in endpoints
    assert ("PATCH", "/api/sessions/{session_id}") in endpoints
    assert ("POST", "/api/models/providers/connect") in endpoints
    assert ("GET", "/api/openapi/catalog") in endpoints
    assert endpoints[("POST", "/api/auth/login")]["auth"] is False
    assert endpoints[("GET", "/api/sessions")]["auth"] is True
    assert endpoints[("GET", "/api/sessions")]["docs_url"].startswith("/docs#")

    labels = {group["key"]: group["label"] for group in data["groups"]}
    assert labels["health"] == "平台状态"
    assert labels["sessions"] == "会话管理"
    assert labels["models"] == "模型配置"
    assert labels["openapi"] == "开放平台"
