"""MCP 客户端配置 API：CRUD → patch 重生成（dsh 热加载载体）→ 工具聚合查询。

同时提供平台自身 MCP Server 的信息查询与连通性自测端点。
"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..config import settings
from ..core.mcp_registry import list_all_tools, list_server_tools, write_patches
from ..database import get_db
from ..models import McpServer, PlatformMcpAuth
from ..schemas import McpServerIn, McpServerOut, PlatformMcpAuthIn

router = APIRouter(prefix="/api/mcp", tags=["mcp"])


def _refresh_patches(db: Session) -> None:
    """任何配置变更后重生成全部 patch 文件；下一次 run 自动生效。"""
    servers = db.query(McpServer).order_by(McpServer.created_at).all()
    write_patches(servers)


def _get_server(db: Session, server_id: str) -> McpServer:
    server = db.get(McpServer, server_id)
    if server is None:
        raise HTTPException(status_code=404, detail="MCP 服务器不存在")
    return server


def _validate_transport(body: McpServerIn) -> None:
    if body.transport == "stdio" and not body.command:
        raise HTTPException(status_code=400, detail="stdio 传输必须提供 command")
    if body.transport == "streamable-http" and not body.url:
        raise HTTPException(status_code=400, detail="streamable-http 必须提供 url")


# ------------------------------------------------------------ 平台自身 MCP Server
def _platform_url(request: Request) -> str:
    """基于当前请求的 base_url 拼出可对外复制的完整接入地址。"""
    base = str(request.base_url).rstrip("/")
    return f"{base}{settings.platform_mcp_mount}{settings.platform_mcp_path}"


def _platform_auth(db: Session) -> PlatformMcpAuth:
    """读取平台 MCP 鉴权配置；首次访问时创建默认单例（免鉴权）。"""
    row = db.get(PlatformMcpAuth, "default")
    if row is None:
        row = PlatformMcpAuth(id="default", token_enabled=False, access_token="")
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


async def _platform_tools() -> list[dict]:
    """从 fastmcp 注册表内省平台工具（名称/描述/参数 schema）。"""
    from fastmcp import Client

    from ..mcp_server.platform_server import mcp

    async with Client(mcp) as client:
        tools = await client.list_tools()

    items = []
    for tool in tools:
        schema = getattr(tool, "inputSchema", None) or getattr(tool, "input_schema", None) or {}
        props = schema.get("properties", {}) if isinstance(schema, dict) else {}
        required = set(schema.get("required", [])) if isinstance(schema, dict) else set()
        items.append(
            {
                "name": tool.name,
                "description": getattr(tool, "description", "") or "",
                "params": [
                    {
                        "name": pname,
                        "type": (pdef.get("type") or "any") if isinstance(pdef, dict) else "any",
                        "required": pname in required,
                        "default": pdef.get("default") if isinstance(pdef, dict) else None,
                        "description": pdef.get("description", "") if isinstance(pdef, dict) else "",
                    }
                    for pname, pdef in props.items()
                ],
            }
        )
    return items


@router.get("/platform-server")
async def platform_server_info(
    request: Request, db: Session = Depends(get_db)
) -> dict:
    """平台 MCP Server 的接入信息：地址、传输方式、鉴权状态与工具清单。"""
    from ..mcp_server.platform_server import mcp

    tools = await _platform_tools()
    return {
        "name": mcp.name,
        "transport": "streamable-http",
        "url": _platform_url(request),
        "url_path": f"{settings.platform_mcp_mount}{settings.platform_mcp_path}",
        "auth": {"token_enabled": bool(_platform_auth(db).token_enabled)},
        "tools": tools,
        "tool_count": len(tools),
    }


@router.get("/platform-server/auth")
def platform_server_auth(db: Session = Depends(get_db)) -> dict:
    """读取平台 MCP Server 的鉴权开关状态。"""
    return {"token_enabled": bool(_platform_auth(db).token_enabled)}


@router.put("/platform-server/auth")
def update_platform_server_auth(
    body: PlatformMcpAuthIn, db: Session = Depends(get_db)
) -> dict:
    """开启 / 关闭鉴权。开启后访问 /platform/mcp 必须携带个人中心创建的访问令牌。"""
    row = _platform_auth(db)
    row.token_enabled = bool(body.token_enabled)
    db.commit()
    db.refresh(row)
    from ..mcp_server.platform_server import clear_auth_cache

    clear_auth_cache()
    return {"token_enabled": bool(row.token_enabled)}


@router.get("/platform-server/test")
async def platform_server_test() -> dict:
    """自测：以 MCP 客户端身份真实走一遍握手 + list_tools（进程内传输，结果确定）。"""
    from fastmcp import Client

    from ..mcp_server.platform_server import mcp

    start = time.perf_counter()
    try:
        async with Client(mcp) as client:
            tools = await client.list_tools()
    except Exception as exc:
        return {
            "ok": False,
            "latency_ms": int((time.perf_counter() - start) * 1000),
            "tool_count": 0,
            "error": str(exc),
        }
    return {
        "ok": True,
        "latency_ms": int((time.perf_counter() - start) * 1000),
        "tool_count": len(tools),
        "error": None,
    }


@router.get("/servers", response_model=list[McpServerOut])
def list_servers(db: Session = Depends(get_db)) -> list[McpServer]:
    return db.query(McpServer).order_by(McpServer.created_at).all()


@router.post("/servers", response_model=McpServerOut, status_code=201)
def create_server(body: McpServerIn, db: Session = Depends(get_db)) -> McpServer:
    _validate_transport(body)
    if db.query(McpServer).filter(McpServer.name == body.name).first():
        raise HTTPException(status_code=409, detail=f"serverName 已存在: {body.name}")
    server = McpServer(**body.model_dump())
    db.add(server)
    db.commit()
    db.refresh(server)
    _refresh_patches(db)
    return server


@router.put("/servers/{server_id}", response_model=McpServerOut)
def update_server(server_id: str, body: McpServerIn, db: Session = Depends(get_db)) -> McpServer:
    _validate_transport(body)
    server = _get_server(db, server_id)
    conflict = db.query(McpServer).filter(McpServer.name == body.name, McpServer.id != server_id).first()
    if conflict:
        raise HTTPException(status_code=409, detail=f"serverName 已存在: {body.name}")
    for field, value in body.model_dump().items():
        setattr(server, field, value)
    db.commit()
    db.refresh(server)
    _refresh_patches(db)
    return server


@router.post("/servers/{server_id}/toggle", response_model=McpServerOut)
def toggle_server(server_id: str, db: Session = Depends(get_db)) -> McpServer:
    server = _get_server(db, server_id)
    server.enabled = not server.enabled
    db.commit()
    db.refresh(server)
    _refresh_patches(db)
    return server


@router.delete("/servers/{server_id}", status_code=204)
def delete_server(server_id: str, db: Session = Depends(get_db)) -> None:
    server = _get_server(db, server_id)
    db.delete(server)
    db.commit()
    _refresh_patches(db)


@router.get("/servers/{server_id}/tools")
async def list_tools_of_server(server_id: str, db: Session = Depends(get_db)) -> dict:
    """实时连接单台服务器列出工具；连接失败返回 error 字段，而非 5xx 阻断前端。"""
    server = _get_server(db, server_id)
    if not server.enabled:
        return {"tools": [], "error": "服务器未启用"}
    try:
        tools = await list_server_tools(server)
    except Exception as exc:
        return {"tools": [], "error": str(exc)}
    return {"tools": tools, "error": None}


@router.get("/tools")
async def list_tools(db: Session = Depends(get_db)) -> dict:
    """实时连接所有启用的服务器聚合工具列表；单台失败不阻断，错误单独返回。"""
    tools, errors = await list_all_tools(db)
    return {"tools": tools, "errors": errors}
