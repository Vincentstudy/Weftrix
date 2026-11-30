"""插件 API：安装（第三方清单/安装包）、自研创建、启停、自测。

插件生效范围由 Preset.plugin_ids 控制，因此这里只负责插件本体管理。
"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from ..core import dsh_web
from ..core.agent_team import (
    AGENT_TEAMS_PLUGIN_KEY,
    set_agent_team_enabled,
)
from ..core.plugin_market import (
    fetch_market,
    install_market_plugin,
    list_installed_market_plugins,
    sync_platform_profile,
    uninstall_market_plugin,
)
from ..core.plugins import (
    allowed_plugins,
    build_prompt_fragment,
    build_tool_specs,
    elapsed_ms,
    execute_plugin_tool,
    parse_manifest,
)
from ..database import get_db
from ..models import Plugin, Preset
from ..schemas import MarketInstallIn, PluginIn, PluginOut, PluginTestIn, PluginTestOut

router = APIRouter(prefix="/api/plugins", tags=["plugins"])


def _get(db: Session, plugin_id: str) -> Plugin:
    plugin = db.get(Plugin, plugin_id)
    if plugin is None:
        raise HTTPException(status_code=404, detail="插件不存在")
    return plugin


def _sync_agent_team_enabled(db: Session, plugin: Plugin) -> None:
    """「多 Agent 协作」插件与设置页开关共用同一状态：插件启停同步配置 enabled。"""
    if plugin.key == AGENT_TEAMS_PLUGIN_KEY:
        set_agent_team_enabled(db, bool(plugin.enabled))


def _ensure_key_free(db: Session, key: str, exclude_id: str | None = None) -> None:
    query = db.query(Plugin).filter(Plugin.key == key)
    if exclude_id:
        query = query.filter(Plugin.id != exclude_id)
    if query.first():
        raise HTTPException(status_code=409, detail=f"插件标识已存在: {key}")


def _validate_tools(body: PluginIn) -> None:
    """工具型插件必须至少声明一个工具；内置能力工具用 capability，第三方工具用 request.url。"""
    if body.kind != "tool":
        return
    if not body.tools:
        raise HTTPException(status_code=400, detail="工具型插件必须至少声明一个工具")
    for tool in body.tools:
        if tool.capability:
            if body.source != "builtin":
                raise HTTPException(
                    status_code=400, detail="capability 仅限平台内置插件使用"
                )
            continue
        url = str((tool.request or {}).get("url") or "").strip()
        if not url:
            raise HTTPException(status_code=400, detail=f"工具 {tool.name} 缺少 request.url")


def _ensure_source_allowed(body: PluginIn, existing: Plugin | None = None) -> None:
    """内置插件由平台维护：禁止通过接口新建，也禁止修改其来源。"""
    if existing is None:
        if body.source == "builtin":
            raise HTTPException(status_code=400, detail="平台内置插件由系统维护，请使用 local / upload")
        return
    if existing.source == "builtin" and body.source != "builtin":
        raise HTTPException(status_code=400, detail="平台内置插件的来源不可修改")
    if existing.source != "builtin" and body.source == "builtin":
        raise HTTPException(status_code=400, detail="不能将插件改为平台内置来源")


async def _reload_web_gui() -> dict:
    """市场插件变更后，若官方 Web GUI 正在运行则自动重启，加载最新 profile 组合包。"""
    status = dsh_web.status()
    if not status.get("running"):
        return {"needed": False, "restarted": False}
    try:
        next_status = await dsh_web.start(status.get("port"), restart=True)
    except Exception as exc:  # 重启失败不应影响插件安装/卸载结果
        return {"needed": True, "restarted": False, "error": f"DSH Web GUI 自动重启失败：{exc}"}
    if next_status.get("running"):
        return {"needed": True, "restarted": True}
    return {
        "needed": True,
        "restarted": False,
        "error": next_status.get("error") or "DSH Web GUI 自动重启失败",
    }


# ---------------------------------------------------------------- 示例模板
_SAMPLES = [
    {
        "key": "answer-marker",
        "name": "回答标记插件",
        "version": "1.0.0",
        "author": "Weftrix 平台",
        "description": "在每次回答末尾追加固定标记，便于验证插件是否在某个 Preset 生效。",
        "kind": "prompt",
        "source": "local",
        "enabled": True,
        "system_prompt": "每次回答的最后一行必须单独输出：[插件生效] answer-marker",
        "tools": [],
    },
    {
        "key": "platform-health",
        "name": "平台健康检查插件",
        "version": "1.0.0",
        "author": "Weftrix 平台",
        "description": "声明一个可被模型调用的 HTTP 工具，实时读取平台健康状态接口。",
        "kind": "tool",
        "source": "upload",
        "enabled": True,
        "system_prompt": "当用户询问平台健康状态时，调用 platform_health 工具获取真实结果，不要编造。",
        "tools": [
            {
                "name": "platform_health",
                "description": "读取 Weftrix 平台 /api/health 健康状态",
                "parameters": {"type": "object", "properties": {}, "required": []},
                "request": {"method": "GET", "url": "http://127.0.0.1:8000/api/health", "timeout": 10},
            }
        ],
    },
]


@router.get("/market")
async def plugin_market(
    page: int = 1,
    page_size: int = 24,
    q: str = "",
    category: str = "",
    refresh: bool = False,
) -> dict:
    """插件市场：分页返回 dsh-market 社区目录中的插件（按发布时间倒序）。"""
    try:
        return await fetch_market(
            page=max(1, page),
            page_size=max(1, min(page_size, 60)),
            query=q,
            category=category,
            refresh=refresh,
        )
    except Exception as exc:  # 网络异常时回退为可读提示
        detail = str(exc) or type(exc).__name__
        raise HTTPException(status_code=502, detail=f"插件市场暂不可用：{detail}") from exc


@router.get("/samples")
def plugin_samples() -> list[dict]:
    """内置示例清单：前端一键填充，也是第三方插件清单的格式参考。"""
    return _SAMPLES


@router.get("/market/installed")
async def installed_market_plugins() -> dict:
    """已安装的市场插件：读取 dsh web profile 依赖并补充目录元信息。"""
    try:
        return await list_installed_market_plugins()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"读取已安装插件失败：{exc}") from exc


@router.post("/market/install")
async def install_from_market(body: MarketInstallIn) -> dict:
    """安装市场插件：调用 dsh CLI 写入 web profile（pnpm add）。

    allow_incompatible=true 时自动授予 dsh 版本豁免后重试（兼容模式）。
    安装成功后若官方 Web GUI 正在运行，自动重启以加载最新组合包。
    """
    try:
        result = await install_market_plugin(body.name, allow_incompatible=body.allow_incompatible)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:  # dsh CLI 缺失等环境问题
        raise HTTPException(status_code=503, detail=str(exc) or type(exc).__name__) from exc
    if result.get("ok"):
        result["gui_restart"] = await _reload_web_gui()
    return result


@router.post("/market/uninstall")
async def uninstall_from_market(body: MarketInstallIn) -> dict:
    """卸载市场插件：调用 dsh CLI 从 web profile 移除（pnpm remove）。

    卸载成功后若官方 Web GUI 正在运行，自动重启以卸载对应扩展。
    """
    try:
        result = await uninstall_market_plugin(body.name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:  # dsh CLI 缺失等环境问题
        raise HTTPException(status_code=503, detail=str(exc) or type(exc).__name__) from exc
    if result.get("ok"):
        result["gui_restart"] = await _reload_web_gui()
    return result


@router.post("/market/sync-platform")
async def sync_platform() -> dict:
    """手动触发平台聊天 profile（weftrix）与 web 侧已装插件的声明式同步。

    聊天型插件（注册工具/子 Agent）补进 weftrix；非聊天型或已从 web 卸载的
    插件依赖从 weftrix 移除。幂等，可随时调用。
    """
    try:
        return await sync_platform_profile()
    except RuntimeError as exc:  # dsh CLI 缺失等环境问题
        raise HTTPException(status_code=503, detail=str(exc)) from exc


# ---------------------------------------------------------------- UI 清单
@router.get("/ui-manifest")
def plugin_ui_manifest(
    preset_id: str | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """聚合启用插件声明的 UI 入口（routes / settingsTabs）。

    基础实现：
    - 只返回 enabled 的插件；传 preset_id 时再按该 Preset 的 plugin_ids 过滤；
    - ``component`` 只是前端本地组件白名单的 key，后端不下发任何远程代码；
    - 无 UI 声明时返回空列表，前端保持现有静态路由不变。
    """
    query = db.query(Plugin).filter(Plugin.enabled.is_(True))
    if preset_id:
        preset = db.get(Preset, preset_id)
        if preset is not None:
            allowed_ids = {p.id for p in allowed_plugins(db, preset)}
            query = query.filter(Plugin.id.in_(allowed_ids))
    plugins = query.order_by(Plugin.installed_at).all()

    routes: list[dict] = []
    settings_tabs: list[dict] = []
    for plugin in plugins:
        ui = plugin.ui if isinstance(plugin.ui, dict) else {}
        for route in ui.get("routes") or []:
            if not isinstance(route, dict) or not route.get("path") or not route.get("component"):
                continue
            routes.append({**route, "pluginKey": plugin.key})
        for tab in ui.get("settingsTabs") or []:
            if not isinstance(tab, dict) or not tab.get("key") or not tab.get("component"):
                continue
            settings_tabs.append({**tab, "pluginKey": plugin.key})
    return {"version": 1, "routes": routes, "settingsTabs": settings_tabs}


# ---------------------------------------------------------------- CRUD
@router.get("", response_model=list[PluginOut])
def list_plugins(db: Session = Depends(get_db)) -> list[Plugin]:
    return db.query(Plugin).order_by(Plugin.installed_at).all()


@router.post("", response_model=PluginOut, status_code=201)
def create_plugin(body: PluginIn, db: Session = Depends(get_db)) -> Plugin:
    _ensure_source_allowed(body)
    _ensure_key_free(db, body.key)
    _validate_tools(body)
    plugin = Plugin(**body.model_dump())
    db.add(plugin)
    db.commit()
    db.refresh(plugin)
    return plugin


@router.post("/install", response_model=PluginOut, status_code=201)
async def install_plugin(file: UploadFile = File(...), db: Session = Depends(get_db)) -> Plugin:
    """安装第三方插件：上传 .json 清单或含 plugin.json 的 .zip 包。"""
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="安装包为空")
    try:
        manifest = parse_manifest(raw, file.filename or "plugin.json")
        body = PluginIn(**{**manifest, "source": "upload"})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # Pydantic 校验失败统一转 400
        raise HTTPException(status_code=400, detail=f"插件清单校验失败: {exc}") from exc

    _ensure_key_free(db, body.key)
    _validate_tools(body)
    plugin = Plugin(**body.model_dump())
    db.add(plugin)
    db.commit()
    db.refresh(plugin)
    return plugin


@router.put("/{plugin_id}", response_model=PluginOut)
def update_plugin(plugin_id: str, body: PluginIn, db: Session = Depends(get_db)) -> Plugin:
    plugin = _get(db, plugin_id)
    _ensure_source_allowed(body, plugin)
    _ensure_key_free(db, body.key, exclude_id=plugin_id)
    _validate_tools(body)
    for field, value in body.model_dump().items():
        setattr(plugin, field, value)
    _sync_agent_team_enabled(db, plugin)
    db.commit()
    db.refresh(plugin)
    return plugin


@router.post("/{plugin_id}/toggle", response_model=PluginOut)
def toggle_plugin(plugin_id: str, db: Session = Depends(get_db)) -> Plugin:
    plugin = _get(db, plugin_id)
    plugin.enabled = not plugin.enabled
    _sync_agent_team_enabled(db, plugin)
    db.commit()
    db.refresh(plugin)
    return plugin


@router.delete("/{plugin_id}", status_code=204)
def delete_plugin(plugin_id: str, db: Session = Depends(get_db)) -> None:
    plugin = _get(db, plugin_id)
    if plugin.source == "builtin":
        raise HTTPException(status_code=400, detail="平台内置插件不可删除，可停用或从 Preset 中排除")
    db.delete(plugin)
    db.commit()


# ---------------------------------------------------------------- 自测
@router.post("/{plugin_id}/test", response_model=PluginTestOut)
async def test_plugin(plugin_id: str, body: PluginTestIn, db: Session = Depends(get_db)) -> PluginTestOut:
    """插件自测：返回注入内容预览；指定 tool 时真实发起一次 HTTP 工具调用。"""
    plugin = _get(db, plugin_id)
    prompt_preview = build_prompt_fragment([plugin]).strip()
    tool_specs = build_tool_specs([plugin])
    names = [spec["function"]["name"] for spec in tool_specs]

    if not body.tool:
        return PluginTestOut(
            ok=True,
            kind=plugin.kind,
            prompt_preview=prompt_preview,
            tool_names=names,
            latency_ms=0,
        )

    full_name = body.tool if body.tool.startswith("plugin__") else f"plugin__{plugin.key}__{body.tool}"
    if full_name not in names:
        return PluginTestOut(
            ok=False,
            kind=plugin.kind,
            prompt_preview=prompt_preview,
            tool_names=names,
            error=f"插件未声明该工具: {body.tool}",
        )

    start = time.perf_counter()
    try:
        result = await execute_plugin_tool(
            plugin, full_name.rsplit("__", 1)[1], body.arguments
        )
    except Exception as exc:
        return PluginTestOut(
            ok=False,
            kind=plugin.kind,
            prompt_preview=prompt_preview,
            tool_names=names,
            latency_ms=elapsed_ms(start),
            error=str(exc),
        )
    return PluginTestOut(
        ok=True,
        kind=plugin.kind,
        prompt_preview=prompt_preview,
        tool_names=names,
        result=result,
        latency_ms=elapsed_ms(start),
    )
