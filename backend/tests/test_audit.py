"""系统审计测试：采集落库、筛选、总览统计与权限校验。"""
from __future__ import annotations

import time

import httpx


def _wait_logs(client: httpx.Client, **params) -> dict:
    """审计写入为异步队列，轮询等待落库。"""
    deadline = time.time() + 8
    last: dict = {}
    while time.time() < deadline:
        resp = client.get("/api/audit/logs", params={"page_size": 10, **params})
        assert resp.status_code == 200, resp.text
        last = resp.json()
        if last["total"]:
            return last
        time.sleep(0.2)
    return last


def test_audit_captures_feature_usage(client):
    # 触发一次真实的业务请求（唯一 query，避免与其它测试的重复请求去重）
    client.get("/api/sessions", params={"audit_case": "capture"})

    data = _wait_logs(client, module="会话", username="admin")
    assert data["total"] >= 1
    item = data["items"][0]
    assert item["username"] == "admin"
    assert item["module"] == "会话"
    assert item["method"] == "GET"
    assert item["action"] == "查看"
    assert item["status_code"] < 400


def test_audit_records_login(client):
    data = _wait_logs(client, module="登录认证")
    assert data["total"] >= 1
    assert any(i["action"] == "账号密码登录" for i in data["items"])


def test_audit_skips_polling_endpoints(client):
    client.get("/api/chat/active-runs")
    # 侧栏用量卡片心跳：属于自动轮询，不应产生审计记录
    client.get("/api/usage/stats", params={"days": 14, "tz_offset": -480})
    time.sleep(1.2)
    resp = client.get("/api/audit/logs", params={"keyword": "active-runs"})
    assert resp.status_code == 200
    assert resp.json()["total"] == 0
    usage = client.get("/api/audit/logs", params={"keyword": "/api/usage"})
    assert usage.status_code == 200
    assert usage.json()["total"] == 0


def test_audit_filters_and_errors(client):
    client.get("/api/sessions/not-exist-audit-case")

    failed = _wait_logs(client, result="error", keyword="not-exist-audit-case")
    assert failed["total"] >= 1
    assert failed["items"][0]["status_code"] >= 400

    keyword = client.get("/api/audit/logs", params={"keyword": "/api/sessions"})
    assert keyword.status_code == 200
    assert keyword.json()["total"] >= 1

    empty = client.get("/api/audit/logs", params={"username": "no-such-user-audit"})
    assert empty.status_code == 200
    assert empty.json()["total"] == 0


def test_audit_overview(client):
    resp = client.get("/api/audit/overview")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_today"] >= 1
    assert body["total_all"] >= 1
    assert body["users_today"] >= 1
    assert isinstance(body["modules"], list)
    assert isinstance(body["users"], list)


def test_audit_requires_permission(client, base_url):
    created = client.post(
        "/api/rbac/users",
        json={
            "username": "audit_no_perm",
            "password": "pass1234",
            "display_name": "无权限用户",
            "phone": "",
            "role_ids": [],
        },
    )
    assert created.status_code == 201, created.text

    with httpx.Client(base_url=base_url, timeout=10) as anon:
        login = anon.post(
            "/api/auth/login", json={"username": "audit_no_perm", "password": "pass1234"}
        )
        assert login.status_code == 200
        anon.headers["Authorization"] = f"Bearer {login.json()['token']}"
        assert anon.get("/api/audit/logs").status_code == 403
        assert anon.get("/api/audit/overview").status_code == 403
