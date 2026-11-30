"""MCP 客户端注册中心。

职责：
1. 将数据库中启用的 McpServer 记录渲染为官方 @deepseek-ai/dsh-mcp-client
   的 patch YAML（每台服务器一条配置项），写入 $DSH_HOME/patches/，供 dsh
   运行时热加载（DeepSeekHarness(patches=(...))）。
2. 通过 fastmcp Client 实时连接已配置服务器，列出/调用工具，
   供后台"已发现工具"页与本地运行时工具桥使用。

工具命名遵循官方约定：mcp__<serverName>__<rawName>。
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from ..config import settings

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from ..models import McpServer


# ---------------------------------------------------------------- patch 生成
def server_to_patch_entry(server: "McpServer") -> dict[str, Any]:
    """把一条 McpServer 记录转成 dsh-mcp-client 配置项。"""
    config: dict[str, Any] = {
        "serverName": server.name,
        "transport": server.transport,
        "toolCallTimeoutMs": server.tool_call_timeout_ms,
        "failOnStartupError": server.fail_on_startup_error,
    }
    if server.transport == "stdio":
        config["command"] = server.command
        if server.args:
            config["args"] = server.args
        if server.env:
            config["env"] = server.env
        if server.cwd:
            config["cwd"] = server.cwd
    else:
        config["url"] = server.url
        if server.headers:
            config["headers"] = server.headers
    return {
        # 用 insert 语义把 mcp-client 插件实例插入 cordis 配置：
        # 裸 {id, name, config} 只修改已声明插件，profile 中未声明时是 no-op
        "insert": [
            {
                "id": f"mcp-{server.name}",
                "name": "@deepseek-ai/dsh-mcp-client",
                "config": config,
            }
        ]
    }


def write_patches(servers: list["McpServer"], target_dir: Path | None = None) -> tuple[str, ...]:
    """为给定的启用服务器生成 patch 文件；返回绝对路径元组（dsh patches 参数）。

    文件命名 00-mcp-<serverName>.patch.yml，编号留出人工插入其他层的空间。
    已禁用/已删除服务器的旧 patch 文件会被清理；target_dir 可指向按 Preset 隔离的子目录。
    """
    patches_dir: Path = target_dir or settings.patches_dir
    patches_dir.mkdir(parents=True, exist_ok=True)

    expected = set()
    for idx, s in enumerate([s for s in servers if s.enabled]):
        path = patches_dir / f"{idx:02d}-mcp-{s.name}.patch.yml"
        body = yaml.safe_dump([server_to_patch_entry(s)], allow_unicode=True, sort_keys=False)
        # 内容不变就不重写：patch 的 mtime 参与 harness 池指纹，
        # 每次覆盖会让复用中的进程被判定为“配置已变”而强制重建（冷启动 10s+）
        try:
            if path.is_file() and path.read_text(encoding="utf-8") == body:
                expected.add(path.name)
                continue
        except OSError:
            pass
        path.write_text(body, encoding="utf-8")
        expected.add(path.name)

    for old in patches_dir.glob("*-mcp-*.patch.yml"):
        if old.name not in expected:
            old.unlink()

    return tuple(str(p) for p in sorted(patches_dir.glob("*-mcp-*.patch.yml")))


def allowed_mcp_servers(db: "Session", preset: Any) -> list["McpServer"]:
    """解析某 Preset 允许使用的 MCP 服务器。

    - preset 为空或 mcp_server_ids 为 NULL：不限制，继承全部已启用服务器（兼容旧数据）
    - mcp_server_ids 为空列表：该 Preset 明确不启用任何 MCP
    """
    from ..models import McpServer

    servers = (
        db.query(McpServer)
        .filter(McpServer.enabled.is_(True))
        .order_by(McpServer.created_at)
        .all()
    )
    ids = getattr(preset, "mcp_server_ids", None) if preset is not None else None
    if ids is None:
        return servers
    allow = set(ids)
    return [s for s in servers if s.id in allow]


def load_patches_for_preset(db: "Session", preset: Any) -> tuple[str, ...]:
    """按 Preset 过滤后生成独立 patch 目录，避免不同 Preset 并发运行时互相覆盖。"""
    servers = allowed_mcp_servers(db, preset)
    key = f"preset-{preset.id}" if preset is not None else "preset-default"
    return write_patches(servers, settings.patches_dir / key)


# ---------------------------------------------------------------- 工具发现/调用
def _make_client(server: "McpServer"):
    """按传输方式构造 fastmcp Client。"""
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport, StdioTransport

    if server.transport == "streamable-http":
        if not server.url:
            raise ValueError(f"服务器 {server.name} 缺少 url")
        return Client(StreamableHttpTransport(url=server.url, headers=server.headers or None))
    # stdio
    if not server.command:
        raise ValueError(f"服务器 {server.name} 缺少 command")
    transport = StdioTransport(
        command=server.command,
        args=server.args or [],
        env=server.env or None,
        cwd=server.cwd or None,
    )
    return Client(transport)


async def list_server_tools(server: "McpServer") -> list[dict[str, Any]]:
    """连接单台服务器并列出工具（带超时，失败抛异常由调用方显性处理）。"""
    timeout = max(server.tool_call_timeout_ms / 1000, 5)

    async def _list() -> list[dict[str, Any]]:
        async with _make_client(server) as client:
            tools = await client.list_tools()
            return [
                {
                    "server": server.name,
                    "name": t.name,
                    "full_name": f"mcp__{server.name}__{t.name}",
                    "description": (t.description or "")[:200],
                    "input_schema": getattr(t, "input_schema", None)
                    or getattr(t, "inputSchema", None)
                    or {"type": "object", "properties": {}},
                }
                for t in tools
            ]

    return await asyncio.wait_for(_list(), timeout=timeout)


async def _aggregate_tools(servers: list["McpServer"]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    tools: list[dict[str, Any]] = []
    errors: dict[str, str] = {}
    for s in servers:
        try:
            tools.extend(await list_server_tools(s))
        except Exception as exc:
            errors[s.name] = str(exc)
    return tools, errors


async def list_all_tools(db: "Session") -> tuple[list[dict[str, Any]], dict[str, str]]:
    """聚合所有启用服务器的工具；返回 (tools, errors)。失败服务器不阻断整体。"""
    from ..models import McpServer

    servers = db.query(McpServer).filter(McpServer.enabled.is_(True)).all()
    return await _aggregate_tools(servers)


async def list_tools_for_servers(
    db: "Session", server_names: list[str]
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """仅聚合指定服务器（Preset 白名单）的工具，供运行时注入模型工具列表。"""
    from ..models import McpServer

    if not server_names:
        return [], {}
    servers = (
        db.query(McpServer)
        .filter(McpServer.enabled.is_(True), McpServer.name.in_(server_names))
        .order_by(McpServer.created_at)
        .all()
    )
    return await _aggregate_tools(servers)


async def call_mcp_tool(db: "Session", server_name: str, tool_name: str, args: dict[str, Any]) -> str:
    """调用指定服务器上的工具，返回文本结果。供本地运行时工具桥使用。"""
    from ..models import McpServer

    server = db.query(McpServer).filter(McpServer.name == server_name, McpServer.enabled.is_(True)).first()
    if server is None:
        raise ValueError(f"MCP 服务器不存在或未启用: {server_name}")

    async with _make_client(server) as client:
        result = await client.call_tool(tool_name, args, timeout=server.tool_call_timeout_ms / 1000)

    # 结果规范化：按块顺序拼接文本；结构化内容追加为 JSON
    parts: list[str] = []
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        parts.append(text if text is not None else str(block))
    structured = getattr(result, "structured_content", None) or getattr(result, "structuredContent", None)
    if structured:
        import json

        parts.append(json.dumps(structured, ensure_ascii=False))
    return "\n".join(parts) if parts else "(空结果)"
