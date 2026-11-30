"""认证功能测试：未登录拦截、登录成功/失败、令牌访问。"""
from __future__ import annotations

import httpx


def test_protected_apis_require_auth(base_url):
    """未携带令牌访问受保护接口一律 401；健康检查与登录保持公开。"""
    with httpx.Client(base_url=base_url, timeout=10) as anon:
        assert anon.get("/api/health").status_code == 200
        assert anon.get("/api/sessions").status_code == 401
        assert anon.get("/api/models").status_code == 401
        assert anon.get("/api/presets").status_code == 401
        assert anon.get("/api/mcp/servers").status_code == 401
        assert anon.get("/api/traces/sessions/x").status_code == 401


def test_login_wrong_password(base_url):
    with httpx.Client(base_url=base_url, timeout=10) as anon:
        resp = anon.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
        assert resp.status_code == 401
        resp = anon.post("/api/auth/login", json={"username": "ghost", "password": "x"})
        assert resp.status_code == 401


def test_login_and_me_and_token_query_param(base_url):
    with httpx.Client(base_url=base_url, timeout=10) as anon:
        resp = anon.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert resp.status_code == 200, resp.text
        token = resp.json()["token"]

        # Bearer 方式
        resp = anon.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.json()["username"] == "admin"

        # ?token= 方式（SSE EventSource 无法携带请求头）
        resp = anon.get("/api/sessions", params={"token": token})
        assert resp.status_code == 200

        # 伪造令牌
        resp = anon.get("/api/sessions", headers={"Authorization": "Bearer forged.token"})
        assert resp.status_code == 401
