"""MCP 桥接：SDK 模式下平台工具注册 / 权限 / ask_user 回调的回归测试。"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

from app.core import mcp_bridge, run_manager
from app.core.dsh_runtime import DshRuntime, ModelParams, RuntimeContext, _platform_tool_name
from app.schemas import AskCreateIn

BACKEND = Path(__file__).resolve().parents[1]


def _context(tmp_path: Path, access_mode: str = "full") -> SimpleNamespace:
    return SimpleNamespace(
        mode="agent",
        access_mode=access_mode,
        workspace_dir=str(tmp_path),
        plugin_tools=(),
    )


def test_tool_specs_cover_all_builtins_and_ask_user():
    ctx = _context(Path("."))
    names = {spec["name"] for spec in mcp_bridge.tool_specs(ctx)}
    # 内置四组工具 + 用户提问
    assert {"fs__list_files", "office__read_document", "ssh__exec", "shell__exec"} <= names
    assert "ask_user" in names


def test_bridge_patch_spawns_bridge_module(tmp_path):
    ctx = _context(tmp_path)
    entry = mcp_bridge.bridge_patch(ctx, "sess-1")
    cfg = entry["insert"][0]["config"]
    assert cfg["serverName"] == mcp_bridge.BRIDGE_SERVER_NAME
    assert cfg["command"] == sys.executable
    assert cfg["args"][:3] == ["-m", "app.core.mcp_bridge", "--manifest"]
    assert Path(cfg["args"][3]).is_file()
    assert cfg["cwd"] == str(BACKEND)


def test_platform_tool_name_restores_platform_prefix():
    assert (
        _platform_tool_name("mcp__aiops-platform-tools__shell__exec") == "shell__exec"
    )
    assert _platform_tool_name("mcp__other__http__get") == "mcp__other__http__get"


def test_bridge_stdio_runs_tools_and_enforces_permission(tmp_path):
    async def _run():
        from fastmcp import Client
        from fastmcp.client.transports import StdioTransport

        ctx = _context(tmp_path, access_mode="workspace")
        manifest = mcp_bridge.write_manifest(ctx, "sess-tools")
        transport = StdioTransport(
            command=sys.executable,
            args=["-m", "app.core.mcp_bridge", "--manifest", str(manifest)],
            cwd=str(BACKEND),
        )
        async with Client(transport) as client:
            tools = {t.name for t in await client.list_tools()}
            assert "shell__exec" in tools and "ask_user" in tools

            await client.call_tool("fs__write_file", {"path": "x.txt", "content": "hello"})
            read = await client.call_tool("fs__read_file", {"path": "x.txt"})
            assert "hello" in read.content[0].text

            # 工作区内修改：删除属于高危操作，必须被拦截
            denied = await client.call_tool(
                "fs__delete_file", {"path": "x.txt"}, raise_on_error=False
            )
            assert getattr(denied, "is_error", False) or getattr(denied, "isError", False)

            # 权限提升后同一进程立即生效（清单每次调用重读）
            ctx.access_mode = "full"
            mcp_bridge.write_manifest(ctx, "sess-tools")
            deleted = await client.call_tool("fs__delete_file", {"path": "x.txt"})
            assert "删除" in deleted.content[0].text or "x.txt" in deleted.content[0].text

    asyncio.run(_run())


def test_internal_ask_roundtrip():
    """桥接子进程 → 平台内部接口 → 前端回答 的完整回路。"""
    from app.api.chat import internal_ask
    from app.core.user_ask import submit_answer

    events: list[tuple[str, dict]] = []
    state = run_manager.RunState(run_id="ask-run", session_id="ask-session")
    state.emit = lambda kind, payload: events.append((kind, payload))
    run_manager.run_manager._runs["ask-run"] = state

    async def _run():
        task = asyncio.create_task(
            internal_ask(
                AskCreateIn(
                    session_id="ask-session",
                    question="选择要重启的服务？",
                    suggestions=["nginx", "mysql"],
                ),
                x_bridge_token=mcp_bridge.bridge_token(),
            )
        )
        while not events:
            await asyncio.sleep(0.01)
        ask_id = events[0][1]["ask_id"]
        assert events[0][0] == "user/ask"
        assert submit_answer(ask_id, "nginx")
        result = await task
        assert result == {"answer": "nginx", "timed_out": False}
        assert events[-1][0] == "user/ask/answered"

    asyncio.run(_run())


def test_image_model_falls_back_to_local():
    ctx = RuntimeContext(
        model_params=ModelParams(provider="dashscope", model="qwen-image-2.1-pro"),
        access_mode="full",
    )
    assert DshRuntime(ctx).mode == "local"


def test_chat_mode_has_no_bridge():
    assert mcp_bridge.bridge_enabled(SimpleNamespace(mode="chat")) is False
