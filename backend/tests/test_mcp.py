"""MCP 功能闭环测试。

自闭环设计：把平台自身的 MCP Server（/platform/mcp）注册为 MCP 客户端
服务器，验证：
1. 后台配置 CRUD 与 patch 文件生成（dsh 热加载载体）
2. GET /api/mcp/tools 实时发现并聚合工具
3. 聊天中通过 mcp__platform__<tool> 指令真实调用平台工具（本地运行时桥）
"""
from __future__ import annotations

import json

from conftest import BASE_URL


def _register_platform_server(client) -> dict:
    resp = client.post(
        "/api/mcp/servers",
        json={
            "name": "platform",
            "transport": "streamable-http",
            "url": f"{BASE_URL}/platform/mcp",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_mcp_server_crud_and_patch_files(client, tmp_path):
    server = _register_platform_server(client)
    assert server["enabled"] is True

    # 重名冲突
    resp = client.post(
        "/api/mcp/servers",
        json={"name": "platform", "transport": "streamable-http", "url": "http://x/mcp"},
    )
    assert resp.status_code == 409

    # 参数校验
    resp = client.post("/api/mcp/servers", json={"name": "bad", "transport": "stdio"})
    assert resp.status_code == 400
    resp = client.post(
        "/api/mcp/servers", json={"name": "bad2", "transport": "streamable-http"}
    )
    assert resp.status_code == 400

    # patch 文件已按官方 dsh-mcp-client schema 生成
    import os
    from pathlib import Path

    patches_dir = Path(os.environ["AIOPS_DSH_HOME"]) / "patches"
    patches = sorted(patches_dir.glob("*-mcp-platform.patch.yml"))
    assert len(patches) == 1

    import yaml

    entries = yaml.safe_load(patches[0].read_text(encoding="utf-8"))
    entry = entries[0]["insert"][0]  # insert 语义：向 cordis 配置插入插件实例
    assert entry["name"] == "@deepseek-ai/dsh-mcp-client"
    assert entry["config"]["serverName"] == "platform"
    assert entry["config"]["transport"] == "streamable-http"
    assert entry["config"]["url"] == f"{BASE_URL}/platform/mcp"

    # 更新 url → patch 同步更新
    resp = client.put(
        f"/api/mcp/servers/{server['id']}",
        json={**server, "url": f"{BASE_URL}/platform/mcp", "tool_call_timeout_ms": 30000},
    )
    assert resp.status_code == 200
    entries = yaml.safe_load(patches[0].read_text(encoding="utf-8"))
    assert entries[0]["insert"][0]["config"]["toolCallTimeoutMs"] == 30000

    # 停用 → patch 文件移除
    resp = client.post(f"/api/mcp/servers/{server['id']}/toggle")
    assert resp.json()["enabled"] is False
    assert not list(patches_dir.glob("*-mcp-platform.patch.yml"))

    # 重新启用供后续用例使用
    client.post(f"/api/mcp/servers/{server['id']}/toggle")


def test_mcp_tools_discovery(client):
    """工具聚合接口应发现平台 MCP Server 暴露的全部工具。"""
    resp = client.get("/api/mcp/tools")
    assert resp.status_code == 200
    body = resp.json()
    assert body["errors"] == {}, body["errors"]

    names = {t["full_name"] for t in body["tools"] if t["server"] == "platform"}
    assert "mcp__platform__platform_info" in names
    assert "mcp__platform__list_sessions" in names
    assert "mcp__platform__search_messages" in names
    assert "mcp__platform__list_presets" in names
    assert "mcp__platform__list_model_configs" in names
    # 覆盖扩展后的知识库、工作区、审计、账号等域
    assert "mcp__platform__list_own_knowledge_bases" in names
    assert "mcp__platform__list_workspace_files" in names
    assert "mcp__platform__list_audit_logs" in names
    assert "mcp__platform__list_users" in names
    assert len(names) >= 30


def test_mcp_server_tools_endpoint(client):
    """按服务器 ID 实时列出工具；禁用/不存在时行为显性。"""
    resp = client.get("/api/mcp/servers")
    server = next(s for s in resp.json() if s["name"] == "platform")

    resp = client.get(f"/api/mcp/servers/{server['id']}/tools")
    assert resp.status_code == 200
    body = resp.json()
    assert body["error"] is None
    names = {t["name"] for t in body["tools"]}
    assert "platform_info" in names
    assert all(t["full_name"].startswith("mcp__platform__") for t in body["tools"])

    # 禁用后不连接，返回 error 字段
    client.post(f"/api/mcp/servers/{server['id']}/toggle")
    resp = client.get(f"/api/mcp/servers/{server['id']}/tools")
    assert resp.json() == {"tools": [], "error": "服务器未启用"}
    client.post(f"/api/mcp/servers/{server['id']}/toggle")

    # 不存在的服务器 → 404
    assert client.get("/api/mcp/servers/nonexistent-id/tools").status_code == 404


def test_platform_server_info_and_selftest(client):
    """平台 MCP Server：信息内省 + 进程内握手自测。"""
    resp = client.get("/api/mcp/platform-server")
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "weftrix-platform"
    assert body["transport"] == "streamable-http"
    assert body["url"].endswith("/platform/mcp")
    assert body["tool_count"] == len(body["tools"])
    names = {t["name"] for t in body["tools"]}
    assert {
        "platform_info",
        "list_sessions",
        "search_messages",
        "list_presets",
        "list_model_configs",
    } <= names
    search = next(t for t in body["tools"] if t["name"] == "search_messages")
    assert any(p["name"] == "query" and p["required"] for p in search["params"])

    resp = client.get("/api/mcp/platform-server/test")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True, body
    assert body["tool_count"] >= 30
    assert body["error"] is None


def test_chat_mcp_tool_bridge(client):
    """聊天中携带 mcp__platform__platform_info，轨迹须出现真实工具调用与结果。"""
    resp = client.post("/api/sessions", json={"title": "MCP 闭环"})
    session_id = resp.json()["id"]

    resp = client.post(
        f"/api/chat/sessions/{session_id}/runs",
        data={"text": "请调用 mcp__platform__platform_info 查看平台信息"},
    )
    assert resp.status_code == 201, resp.text
    run_id = resp.json()["run_id"]

    tool_call = tool_result = final = None
    with client.stream("GET", f"/api/chat/sessions/{session_id}/runs/{run_id}/stream") as resp:
        for line in resp.iter_lines():
            if not line.startswith("data: "):
                continue
            event = json.loads(line[6:])
            if event["event_type"] == "tool/call":
                tool_call = event["payload"]
            elif event["event_type"] == "tool/result":
                tool_result = event["payload"]
            elif event["event_type"] == "run/end":
                final = event["payload"]["final_response"]

    assert tool_call is not None and tool_call["tool"] == "mcp__platform__platform_info"
    assert tool_result is not None and tool_result["is_error"] is False
    assert "LiAgent" in tool_result["content"]
    assert "LiAgent" in final

    # 轨迹持久化包含工具事件
    traces = client.get(f"/api/traces/sessions/{session_id}").json()
    trace_types = [t["event_type"] for t in traces]
    assert "tool/call" in trace_types and "tool/result" in trace_types


def test_mcp_tool_bridge_failure_visible(client):
    """未注册服务器的工具调用必须显性失败（不伪造成功）。"""
    resp = client.post("/api/sessions", json={"title": "MCP 失败可见"})
    session_id = resp.json()["id"]
    resp = client.post(
        f"/api/chat/sessions/{session_id}/runs",
        data={"text": "调用 mcp__ghost__nonexistent"},
    )
    run_id = resp.json()["run_id"]

    result = None
    with client.stream("GET", f"/api/chat/sessions/{session_id}/runs/{run_id}/stream") as resp:
        for line in resp.iter_lines():
            if line.startswith("data: "):
                event = json.loads(line[6:])
                if event["event_type"] == "tool/result":
                    result = event["payload"]
                elif event["event_type"] == "run/end":
                    break
    assert result is not None
    assert result["is_error"] is True
    assert "ghost" in result["content"]


def test_direct_platform_mcp_call(client):
    """不经聊天链路，直接用 fastmcp Client 调平台 MCP Server（独立验证）。"""
    import asyncio

    from fastmcp import Client

    async def _call():
        async with Client(f"{BASE_URL}/platform/mcp") as c:
            tools = await c.list_tools()
            result = await c.call_tool("list_model_configs", {})
            return tools, result

    tools, result = asyncio.run(_call())
    tool_names = {t.name for t in tools}
    assert "platform_info" in tool_names
    assert any("deepseek-official" in (getattr(b, "text", "") or "") for b in result.content)
