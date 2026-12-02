"""逐个验证平台 MCP Server 的工具可用性。

覆盖三类断言：
1. 工具目录完整：注册表里的能力都已作为 MCP 工具暴露；
2. 每个工具都能被真实调用，且失败时只允许业务性中文错误（不得出现
   Traceback / AttributeError / TypeError 等实现缺陷）；
3. 关键工具返回结构正确（健康、会话消息、知识库文档、工作区文件等）。
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

from conftest import BASE_URL

EXPECTED_TOOLS = {
    "platform_info",
    "platform_health",
    "list_sessions",
    "get_session_messages",
    "search_messages",
    "list_traces",
    "list_presets",
    "list_model_configs",
    "usage_summary",
    "agent_teams_status",
    "agent_teams_list_teams",
    "agent_teams_team_detail",
    "agent_teams_plan",
    "kb_status",
    "kb_search",
    "kb_list_datasets",
    "list_own_knowledge_bases",
    "list_kb_documents",
    "list_mcp_servers",
    "list_mcp_tools",
    "list_plugins",
    "list_workspace_files",
    "read_workspace_file",
    "list_audit_logs",
    "list_users",
    "list_roles",
    "list_memories",
    "web_search",
    "web_search_status",
    "chat_mode_guard",
}

# 允许的失败：业务校验类中文提示（未配置/未启用/不存在等）
BUSINESS_ERROR_HINTS = (
    "未启用",
    "不存在",
    "尚未",
    "未配置",
    "缺少",
    "需要提供",
    "不支持",
    "未绑定",
)
# 不允许出现：实现缺陷或底层异常泄漏
IMPLEMENTATION_ERRORS = (
    "Traceback",
    "AttributeError",
    "TypeError",
    "KeyError",
    "NameError",
    "IndexError",
    "OperationalError",
    "sqlalchemy",
)


def _is_error(result) -> bool:
    return bool(getattr(result, "is_error", getattr(result, "isError", False)))


def _prepare_data(client) -> tuple[str, dict]:
    """准备会话、知识库与工作区文件，并确保 platform MCP 服务器已注册。"""
    session = client.post("/api/sessions", json={"title": "MCP 工具冒烟"}).json()
    kb = client.post(
        "/api/kb", json={"name": "MCP 冒烟知识库", "description": "工具冒烟测试"}
    ).json()
    workspace = Path(os.environ["AIOPS_WORKSPACE"])
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "mcp-smoke.txt").write_text("MCP 冒烟测试文件内容", encoding="utf-8")

    servers = client.get("/api/mcp/servers").json()
    if not any(item["name"] == "platform" for item in servers):
        client.post(
            "/api/mcp/servers",
            json={
                "name": "platform",
                "transport": "streamable-http",
                "url": f"{BASE_URL}/platform/mcp",
            },
        )
    return session["id"], kb


def _call_all(calls: dict[str, dict]) -> tuple[set[str], dict[str, dict]]:
    """单次连接内列出并逐个调用工具，返回 {name: {is_error, text}}。"""

    async def _inner() -> tuple[set[str], dict[str, dict]]:
        results: dict[str, dict] = {}
        async with Client(f"{BASE_URL}/platform/mcp") as mcp_client:
            tools = await mcp_client.list_tools()
            names = {tool.name for tool in tools}
            for name, args in calls.items():
                # 业务校验失败时 fastmcp 默认抛 ToolError，这里统一收敛为可断言的结果
                try:
                    result = await mcp_client.call_tool(name, args)
                except ToolError as exc:
                    results[name] = {"is_error": True, "text": str(exc)}
                    continue
                text = "\n".join(
                    getattr(block, "text", "") or "" for block in (result.content or [])
                )
                results[name] = {"is_error": _is_error(result), "text": text}
        return names, results

    return asyncio.run(_inner())


@pytest.fixture(scope="module")
def smoke(client):
    session_id, kb = _prepare_data(client)
    calls: dict[str, dict] = {
        "platform_info": {},
        "platform_health": {},
        "list_sessions": {"limit": 5},
        "get_session_messages": {"session_id": session_id, "limit": 5},
        "search_messages": {"query": "MCP", "limit": 3},
        "list_traces": {"session_id": session_id, "limit": 10},
        "list_presets": {},
        "list_model_configs": {},
        "usage_summary": {"days": 7, "tz_offset": -480},
        "agent_teams_status": {},
        "agent_teams_list_teams": {"limit": 5},
        "agent_teams_team_detail": {"team_id": "not-exists"},
        "agent_teams_plan": {"goal": "排查磁盘告警并给出处置建议"},
        "kb_status": {},
        "kb_search": {"question": "连接池耗尽怎么排查", "top_k": 3},
        "kb_list_datasets": {},
        "list_own_knowledge_bases": {},
        "list_kb_documents": {"kb_id": kb["id"], "limit": 5},
        "list_mcp_servers": {},
        "list_mcp_tools": {"server": "platform", "limit": 5},
        "list_plugins": {"limit": 5},
        "list_workspace_files": {"limit": 20},
        "read_workspace_file": {"path": "mcp-smoke.txt"},
        "list_audit_logs": {"limit": 5},
        "list_users": {"limit": 5},
        "list_roles": {},
        "list_memories": {"limit": 5},
        "web_search": {"query": "Kubernetes", "max_results": 3},
        "web_search_status": {},
        "chat_mode_guard": {"text": ""},
    }
    names, results = _call_all(calls)
    return names, results, session_id, kb


def test_tool_catalog_complete(smoke):
    """所有平台能力都必须以 MCP 工具形式暴露。"""
    names, _, _, _ = smoke
    missing = EXPECTED_TOOLS - names
    assert not missing, f"缺少工具: {sorted(missing)}"


def test_every_tool_callable(smoke):
    """每个工具都能执行；失败只允许业务校验错误，不允许实现异常。"""
    names, results, _, _ = smoke
    problems: list[str] = []
    for name in sorted(EXPECTED_TOOLS & names):
        item = results[name]
        text = item["text"]
        leaked = [token for token in IMPLEMENTATION_ERRORS if token in text]
        if leaked:
            problems.append(f"{name} 泄漏实现异常 {leaked}: {text[:200]}")
            continue
        if item["is_error"] and not any(hint in text for hint in BUSINESS_ERROR_HINTS):
            problems.append(f"{name} 失败但缺少业务提示: {text[:200]}")
    assert not problems, "\n".join(problems)


def test_key_tools_return_expected_shape(smoke):
    """关键工具的返回内容正确（不是空壳）。"""
    _, results, session_id, kb = smoke
    assert "LiAgent" in results["platform_info"]["text"]
    assert '"status":"ok"' in results["platform_health"]["text"]
    assert session_id in results["get_session_messages"]["text"]
    assert kb["name"] in results["list_own_knowledge_bases"]["text"]
    assert kb["name"] in results["list_kb_documents"]["text"]
    assert "mcp-smoke.txt" in results["list_workspace_files"]["text"]
    assert "MCP 冒烟测试文件内容" in results["read_workspace_file"]["text"]
    assert "admin" in results["list_users"]["text"]
    assert "mcp__platform__platform_info" in results["list_mcp_tools"]["text"]
    assert '"needs_agent":false' in results["chat_mode_guard"]["text"]
