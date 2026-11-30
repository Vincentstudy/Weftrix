"""细粒度权限审计：全模块强制校验 + 预设/知识库资源级授权。"""
from __future__ import annotations

import uuid

import httpx
import pytest

PASSWORD = "Passw0rd!123"


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _create_role(client: httpx.Client, permissions: list[str]) -> str:
    resp = client.post(
        "/api/rbac/roles",
        json={"name": _unique("权限测试角色"), "description": "自动化测试", "permissions": permissions},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _principal(base_url: str, admin: httpx.Client, permissions: list[str]) -> tuple[httpx.Client, str]:
    role_id = _create_role(admin, permissions)
    username = f"rbac_{uuid.uuid4().hex[:8]}"
    resp = admin.post(
        "/api/rbac/users",
        json={"username": username, "password": PASSWORD, "display_name": username, "role_ids": [role_id]},
    )
    assert resp.status_code == 201, resp.text
    client = httpx.Client(base_url=base_url, timeout=30)
    login = client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    assert login.status_code == 200, login.text
    client.headers["Authorization"] = f"Bearer {login.json()['token']}"
    return client, username


def _create_preset(admin: httpx.Client) -> str:
    resp = admin.post(
        "/api/presets",
        json={"name": _unique("细粒度预设"), "description": "test", "mode": "standard"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _create_kb(admin: httpx.Client, kb_type: str = "qa") -> str:
    resp = admin.post(
        "/api/kb",
        json={"name": _unique("细粒度知识库"), "description": "test", "kb_type": kb_type},
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["id"]


def _kb_body(name: str) -> dict:
    return {"name": name, "description": "test", "enabled": True, "kb_type": "qa", "embedding_model_id": ""}


def test_all_modules_are_denied_without_permission(base_url: str, client: httpx.Client) -> None:
    """仅授予 sessions.read 时，其余所有模块都必须返回 403，不存在默认放行。"""
    limited, _ = _principal(base_url, client, ["sessions.read"])
    try:
        assert limited.get("/api/sessions").status_code == 200

        guarded = [
            "/api/chat/active-runs",
            "/api/traces/sessions/demo",
            "/api/usage/stats",
            "/api/workspace/dirs",
            "/api/scheduled-tasks",
            "/api/memory/items",
            "/api/openapi/catalog",
            "/api/audit/overview",
            "/api/models",
            "/api/presets",
            "/api/kb",
            "/api/mcp/servers",
            "/api/plugins",
            "/api/agent-teams/config",
            "/api/knowledge-base/config",
            "/api/rbac/roles",
            "/api/sms/config",
            "/api/ldap/config",
            "/api/oidc/config",
        ]
        for path in guarded:
            resp = limited.get(path)
            assert resp.status_code == 403, f"{path} 未被权限拦截: {resp.status_code} {resp.text}"

        # 未登记权限策略的接口不能被默认放行
        assert limited.get("/api/not-registered-module").status_code == 403

        # 附件静态资源同样受 files.read 保护：未登录 401，有会话但无权限 403
        anonymous = httpx.Client(base_url=base_url, timeout=30)
        try:
            assert anonymous.get("/api/files/demo.png").status_code == 401
        finally:
            anonymous.close()
        assert limited.get("/api/files/demo.png").status_code == 403
    finally:
        limited.close()


def test_preset_resource_scoped_permission(base_url: str, client: httpx.Client) -> None:
    """预设授权精确到具体 preset：列表过滤、越权写入拒绝、集合新增拒绝。"""
    preset_a = _create_preset(client)
    preset_b = _create_preset(client)

    reader, _ = _principal(base_url, client, [f"presets.read:{preset_a}"])
    try:
        resp = reader.get("/api/presets")
        assert resp.status_code == 200, resp.text
        ids = {item["id"] for item in resp.json()}
        assert preset_a in ids
        assert preset_b not in ids
        # 只读授权不能写入
        assert (
            reader.put(f"/api/presets/{preset_a}", json={"name": _unique("越权修改")}).status_code
            == 403
        )
    finally:
        reader.close()

    manager, _ = _principal(base_url, client, [f"presets.manage:{preset_a}"])
    try:
        # 管理授权隐含查看能力，但列表仍按资源范围过滤
        resp = manager.get("/api/presets")
        assert resp.status_code == 200, resp.text
        ids = {item["id"] for item in resp.json()}
        assert preset_a in ids
        assert preset_b not in ids
        resp = manager.put(f"/api/presets/{preset_a}", json={"name": _unique("授权修改")})
        assert resp.status_code == 200, resp.text
        assert manager.put(f"/api/presets/{preset_b}", json={"name": _unique("越权修改")}).status_code == 403
        # 新建预设属于集合写入，必须拥有模块级 manage
        assert manager.post("/api/presets", json={"name": _unique("越权新建")}).status_code == 403
    finally:
        manager.close()


def test_knowledge_base_resource_scoped_permission(base_url: str, client: httpx.Client) -> None:
    """知识库授权精确到具体 kb：列表过滤、检索裁剪、子资源越权拒绝。"""
    kb_a = _create_kb(client)
    kb_b = _create_kb(client)

    pair = client.post(
        f"/api/kb/{kb_a}/qa-pairs", json={"question": "CPU 告警如何排查", "answer": "查看负载"}
    )
    assert pair.status_code in (200, 201), pair.text
    pair_id = pair.json()["id"]

    reader, _ = _principal(base_url, client, [f"knowledge_base.read:{kb_a}"])
    try:
        resp = reader.get("/api/kb")
        assert resp.status_code == 200, resp.text
        ids = {item["id"] for item in resp.json()["knowledge_bases"]}
        assert ids == {kb_a}

        assert reader.get(f"/api/kb/{kb_a}/qa-pairs").status_code == 200
        assert reader.get(f"/api/kb/{kb_b}/qa-pairs").status_code == 403
        # 子资源按 id 操作时同样校验所属知识库
        assert reader.delete(f"/api/kb/qa-pairs/{pair_id}").status_code == 403

        # 检索未显式指定知识库时，只在授权范围内搜索
        resp = reader.post("/api/kb/search", json={"question": "CPU"})
        assert resp.status_code == 200, resp.text
        assert kb_b not in {hit["kb_id"] for hit in resp.json()["hits"]}

        # 显式指定未授权知识库检索，结果为空
        resp = reader.post("/api/kb/search", json={"question": "CPU", "kb_ids": [kb_b]})
        assert resp.status_code == 200, resp.text
        assert resp.json()["hits"] == []
    finally:
        reader.close()

    manager, _ = _principal(base_url, client, [f"knowledge_base.manage:{kb_a}"])
    try:
        resp = manager.get("/api/kb")
        assert resp.status_code == 200, resp.text
        assert {item["id"] for item in resp.json()["knowledge_bases"]} == {kb_a}
        assert manager.get(f"/api/kb/{kb_a}/qa-pairs").status_code == 200
        resp = manager.put(f"/api/kb/{kb_a}", json=_kb_body(_unique("授权重命名")))
        assert resp.status_code == 200, resp.text
        assert manager.put(f"/api/kb/{kb_b}", json=_kb_body(_unique("越权重命名"))).status_code == 403
        # 新建知识库属于集合写入，必须拥有模块级 manage
        assert manager.post("/api/kb", json={"name": _unique("越权新建")}).status_code == 403
    finally:
        manager.close()


def test_agent_mode_requires_chat_agent_permission(base_url: str, client: httpx.Client) -> None:
    """Chat 模式可用，但 Agent 模式必须拥有 chat.agent 权限。"""
    chat_only, _ = _principal(
        base_url, client, ["sessions.read", "sessions.manage", "chat.run"]
    )
    try:
        session_id = chat_only.post("/api/sessions", json={"title": "chat.agent 校验"}).json()["id"]
        denied = chat_only.post(
            f"/api/chat/sessions/{session_id}/runs",
            data={"text": "生成一份巡检报告", "mode": "agent"},
        )
        assert denied.status_code == 403, denied.text
        assert "chat.agent" in denied.text

        allowed = chat_only.post(
            f"/api/chat/sessions/{session_id}/runs",
            data={"text": "你好", "mode": "chat"},
        )
        assert allowed.status_code in (200, 201), allowed.text
    finally:
        chat_only.close()

    agent_role, _ = _principal(
        base_url, client, ["sessions.read", "sessions.manage", "chat.run", "chat.agent"]
    )
    try:
        session_id = agent_role.post("/api/sessions", json={"title": "agent 可用"}).json()["id"]
        ok = agent_role.post(
            f"/api/chat/sessions/{session_id}/runs",
            data={"text": "你好", "mode": "agent"},
        )
        assert ok.status_code in (200, 201), ok.text
    finally:
        agent_role.close()


@pytest.mark.parametrize(
    "permissions",
    [
        ["presets.read:not-exists"],
        ["knowledge_base.manage:not-exists"],
        ["models.read:any"],
        ["presets.read:"],
        ["unknown.code"],
    ],
)
def test_invalid_scoped_permission_rejected(
    client: httpx.Client, permissions: list[str]
) -> None:
    resp = client.post(
        "/api/rbac/roles",
        json={"name": _unique("非法权限角色"), "description": "", "permissions": permissions},
    )
    assert resp.status_code == 400, resp.text


def test_permission_catalog_covers_all_enforced_codes(client: httpx.Client) -> None:
    """权限目录必须覆盖中间件与 MCP 服务端实际要求的全部权限码。

    新增受控接口或 MCP 工具时若忘记登记权限项，管理员将无法授权，
    只有超级管理员可用，本测试用于防止这类漏配。
    """
    from app.core.rbac import _PATH_RULES
    from app.mcp_server.platform_server import TOOL_PERMISSIONS

    resp = client.get("/api/rbac/permissions")
    assert resp.status_code == 200, resp.text
    groups = resp.json()
    catalog_codes = {item["code"] for group in groups for item in group["items"]}

    enforced = {code for _, read_code, write_code, _, _ in _PATH_RULES for code in (read_code, write_code)}
    enforced |= {code for code in TOOL_PERMISSIONS.values() if code}
    assert enforced - catalog_codes == set(), f"目录缺少权限项: {sorted(enforced - catalog_codes)}"

    # 权限码不允许重复登记
    total = sum(len(group["items"]) for group in groups)
    assert total == len(catalog_codes)

