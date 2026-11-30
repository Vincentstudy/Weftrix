"""个人中心访问令牌测试：权限目录、令牌生命周期、权限范围收敛与 MCP 鉴权。

验证目标：
1. 登录用户可查看权限目录并创建带权限范围的令牌；
2. 令牌可代替登录态访问 REST 接口，但只能访问声明范围内的接口；
3. 令牌可用于平台 MCP Server，且工具列表与调用都按令牌权限过滤；
4. 撤销 / 伪造令牌立即失效。
"""
from __future__ import annotations

import asyncio

import httpx
import pytest
from fastmcp import Client

from conftest import BASE_URL

LOGIN = {"username": "admin", "password": "admin123"}


def _login(base_url: str) -> dict:
    with httpx.Client(base_url=base_url, timeout=10) as anon:
        resp = anon.post("/api/auth/login", json=LOGIN)
        assert resp.status_code == 200, resp.text
        return resp.json()


def test_permission_catalog_and_token_lifecycle(base_url):
    login_token = _login(base_url)["token"]
    auth = {"Authorization": f"Bearer {login_token}"}

    with httpx.Client(base_url=base_url, timeout=10) as api:
        # 权限目录登录即可访问
        catalog = api.get("/api/auth/permission-catalog", headers=auth)
        assert catalog.status_code == 200, catalog.text
        assert catalog.json(), "权限目录不应为空"

        # 非法权限范围：通配 / 未知权限码
        for payload in (
            {"name": "通配", "permissions": ["*"]},
            {"name": "未知", "permissions": ["nope.read"]},
        ):
            resp = api.post("/api/auth/tokens", headers=auth, json=payload)
            assert resp.status_code == 400, f"{payload} -> {resp.status_code} {resp.text}"

        # 创建仅会话读取的令牌
        created = api.post(
            "/api/auth/tokens",
            headers=auth,
            json={"name": "仅会话读取", "permissions": ["sessions.read"], "expires_in_days": 30},
        )
        assert created.status_code == 201, created.text
        payload = created.json()
        raw = payload["token"]
        item = payload["item"]
        assert raw.startswith("wf_pat_")
        assert item["permissions"] == ["sessions.read"]
        assert item["enabled"] is True

        # 列表不返回明文与摘要
        listed = api.get("/api/auth/tokens", headers=auth)
        assert listed.status_code == 200, listed.text
        rows = listed.json()
        assert len(rows) == 1
        assert "token_hash" not in rows[0] and "token" not in rows[0]
        assert rows[0]["token_prefix"] == raw[: len("wf_pat_") + 6]

        tok_auth = {"Authorization": f"Bearer {raw}"}
        # 声明范围内的接口可访问
        assert api.get("/api/sessions", headers=tok_auth).status_code == 200
        # 范围外的接口被拒（models.read 未授予）
        assert api.get("/api/models", headers=tok_auth).status_code == 403
        # /me 返回令牌范围，而不是账号全量权限
        me = api.get("/api/auth/me", headers=tok_auth)
        assert me.status_code == 200, me.text
        assert me.json()["permissions"] == ["sessions.read"]
        assert me.json()["is_superuser"] is False

        # 撤销后立即失效
        assert api.delete(f"/api/auth/tokens/{item['id']}", headers=auth).status_code == 204
        assert api.get("/api/sessions", headers=tok_auth).status_code == 401
        # 令牌也不能再管理个人令牌
        assert api.get("/api/auth/tokens", headers=tok_auth).status_code == 401


def test_token_follows_account_permissions(base_url):
    """不指定权限范围时，令牌跟随账号权限（管理员授权即生效）。"""
    login_token = _login(base_url)["token"]
    auth = {"Authorization": f"Bearer {login_token}"}

    with httpx.Client(base_url=base_url, timeout=10) as api:
        created = api.post(
            "/api/auth/tokens",
            headers=auth,
            json={"name": "跟随账号", "permissions": [], "expires_in_days": 0},
        )
        assert created.status_code == 201, f"不指定权限范围应允许创建: {created.text}"
        payload = created.json()
        raw = payload["token"]
        assert payload["item"]["permissions"] == []

        tok_auth = {"Authorization": f"Bearer {raw}"}
        # 账号是超级管理员，令牌应拥有全部权限
        assert api.get("/api/sessions", headers=tok_auth).status_code == 200
        assert api.get("/api/models", headers=tok_auth).status_code == 200
        me = api.get("/api/auth/me", headers=tok_auth).json()
        assert me["is_superuser"] is True

        # MCP 侧同样跟随账号权限
        async def _mcp_check() -> None:
            async with Client(f"{BASE_URL}/platform/mcp", auth=raw) as mcp_client:
                names = {tool.name for tool in await mcp_client.list_tools()}
                assert "list_users" in names
                assert "list_sessions" in names

        asyncio.run(_mcp_check())

        assert api.delete(
            f"/api/auth/tokens/{payload['item']['id']}", headers=auth
        ).status_code == 204


def test_forged_api_token_rejected(base_url):
    with httpx.Client(base_url=base_url, timeout=10) as api:
        forged = {"Authorization": "Bearer wf_pat_forged_token"}
        assert api.get("/api/sessions", headers=forged).status_code == 401
        assert api.get("/api/auth/me", headers=forged).status_code == 401


def test_mcp_rejects_invalid_token(base_url):
    resp = httpx.post(
        f"{base_url}/platform/mcp",
        headers={
            "Authorization": "Bearer wf_pat_invalid",
            "Accept": "application/json, text/event-stream",
        },
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        timeout=10,
    )
    assert resp.status_code == 401, resp.text


def test_mcp_token_scope_filters_tools(base_url):
    login_token = _login(base_url)["token"]
    auth = {"Authorization": f"Bearer {login_token}"}
    with httpx.Client(base_url=base_url, timeout=10) as api:
        created = api.post(
            "/api/auth/tokens",
            headers=auth,
            json={"name": "MCP 会话只读", "permissions": ["sessions.read"]},
        )
        assert created.status_code == 201, created.text
        raw = created.json()["token"]
        token_id = created.json()["item"]["id"]

    async def _inner() -> None:
        async with Client(f"{BASE_URL}/platform/mcp", auth=raw) as mcp_client:
            names = {tool.name for tool in await mcp_client.list_tools()}
            # 有权限的工具与「登录即可」的基础工具可见
            assert "list_sessions" in names
            assert "platform_info" in names
            # 未授权工具不出现在目录中
            assert "list_users" not in names
            assert "list_model_configs" not in names

            result = await mcp_client.call_tool("list_sessions", {})
            assert not getattr(result, "is_error", False)
            # 直接调用未授权工具被拒绝
            with pytest.raises(Exception) as exc:
                await mcp_client.call_tool("list_users", {})
            assert "权限" in str(exc.value)

    asyncio.run(_inner())

    # 清理：撤销令牌
    with httpx.Client(base_url=base_url, timeout=10) as api:
        api.delete(f"/api/auth/tokens/{token_id}", headers=auth)


def _mcp_initialize(base_url: str, token: str = "") -> httpx.Response:
    headers = {"Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return httpx.post(
        f"{base_url}/platform/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        timeout=10,
    )


def test_mcp_auth_toggle_requires_personal_token(base_url):
    """开启鉴权后必须携带个人中心访问令牌；关闭后恢复匿名可用。"""
    login_token = _login(base_url)["token"]
    auth = {"Authorization": f"Bearer {login_token}"}

    with httpx.Client(base_url=base_url, timeout=10) as api:
        # 默认免鉴权
        cfg = api.get("/api/mcp/platform-server/auth", headers=auth)
        assert cfg.status_code == 200, cfg.text
        assert cfg.json()["token_enabled"] is False

        info = api.get("/api/mcp/platform-server", headers=auth)
        assert info.status_code == 200, info.text
        assert info.json()["auth"]["token_enabled"] is False

        created = api.post(
            "/api/auth/tokens",
            headers=auth,
            json={"name": "MCP 鉴权", "permissions": ["sessions.read"]},
        )
        assert created.status_code == 201, created.text
        raw = created.json()["token"]
        token_id = created.json()["item"]["id"]

        # 免鉴权时匿名可进入 MCP 协议层
        assert _mcp_initialize(base_url).status_code != 401

        try:
            turned = api.put(
                "/api/mcp/platform-server/auth",
                headers=auth,
                json={"token_enabled": True},
            )
            assert turned.status_code == 200, turned.text
            assert turned.json()["token_enabled"] is True

            # 匿名请求被拒，并提示使用访问令牌
            missing = _mcp_initialize(base_url)
            assert missing.status_code == 401, missing.text
            assert "鉴权" in missing.text

            # 无效令牌同样被拒
            assert _mcp_initialize(base_url, "wf_pat_invalid").status_code == 401

            # 个人访问令牌可正常握手，并按令牌权限过滤工具
            async def _with_token() -> None:
                async with Client(f"{BASE_URL}/platform/mcp", auth=raw) as mcp_client:
                    names = {tool.name for tool in await mcp_client.list_tools()}
                    assert "platform_info" in names
                    assert "list_sessions" in names
                    assert "list_users" not in names

            asyncio.run(_with_token())
        finally:
            api.put(
                "/api/mcp/platform-server/auth",
                headers=auth,
                json={"token_enabled": False},
            )
            api.delete(f"/api/auth/tokens/{token_id}", headers=auth)

    # 关闭后匿名恢复可用
    async def _anonymous() -> None:
        async with Client(f"{BASE_URL}/platform/mcp") as mcp_client:
            assert await mcp_client.list_tools()

    asyncio.run(_anonymous())
