"""统一工具注册表：平台内置工具的发现、规格收集、分发执行。

设计理念：一切皆插件。fs__ / office__ / ssh__ / shell__ 虽然底层是 Python 函数，
但对外表现与 Cordis 插件、MCP 工具一致——统一注册、统一发现、统一分发。

注册表分层：
- BUILTIN_REGISTRY：纯 Python 内置工具（fs / office / ssh / shell / ask_user）
  注册时提供 namespace + TOOL_SPECS + executor 函数引用 + deny_checker 函数引用
- plugin__ 走声明式 HTTP（由 local_runtime._call_plugin_tool 处理）
- mcp__ 走 MCP 协议（由 local_runtime._call_tool 处理）

运行时只需要查这个注册表，而不是硬编码 if-elif 链。
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class BuiltinToolGroup:
    """一个命名空间下的内置工具组。"""
    namespace: str                          # fs / office / ssh / shell / ask_user
    tool_specs: list[dict[str, Any]] = field(default_factory=list)
    executor: Callable[..., Any] | None = None  # 统一签名：(full_name, args, *, **context) -> str
    deny_checker: Callable[..., str | None] | None = None  # (command, access_mode) -> str|None；返回 None 表示放行
    supports_session: bool = False          # 是否需要 session_id / workspace_dir
    # 归属插件：内置工具组在插件表中同样有记录，便于统一启停与权限管控
    plugin_key: str | None = None
    # 能力前缀：用于把工具组映射到 capabilities 注册表（如 tool.fs）
    capability_prefix: str | None = None


# ------------------------------------------------------------------ 注册中心
_BUILTIN: dict[str, BuiltinToolGroup] = {}


def register_builtin(group: BuiltinToolGroup) -> None:
    """注册一个内置工具组。"""
    ns = group.namespace
    if ns in _BUILTIN:
        raise RuntimeError(f"内置工具命名空间冲突: {ns}")
    _BUILTIN[ns] = group


def get_builtin(namespace: str) -> BuiltinToolGroup | None:
    return _BUILTIN.get(namespace)


def all_builtin_specs() -> list[dict[str, Any]]:
    """收集所有内置工具的 OpenAI tools 规格。"""
    specs: list[dict[str, Any]] = []
    for g in _BUILTIN.values():
        specs.extend(g.tool_specs)
    return specs


def iter_builtin_groups() -> list[BuiltinToolGroup]:
    """返回所有内置工具组（供插件化装配与插件声明使用）。"""
    return list(_BUILTIN.values())


def specs_for_plugin_keys(keys: set[str]) -> list[dict[str, Any]]:
    """按归属插件收集内置工具规格（供 AIOPS_TOOL_PLUGIN_GATE=on 装配）。

    未声明 plugin_key 的工具组视为平台必备能力，始终保留。
    """
    specs: list[dict[str, Any]] = []
    for group in _BUILTIN.values():
        if group.plugin_key is None or group.plugin_key in keys:
            specs.extend(group.tool_specs)
    return specs


def resolve_tool(full_name: str) -> BuiltinToolGroup | None:
    """根据工具全名（如 fs__list_files / ask_user）找到对应的内置工具组。"""
    # ask_user 是特殊 case，没有双下划线命名空间
    if full_name == "ask_user":
        return _BUILTIN.get("ask_user")
    for ns, group in _BUILTIN.items():
        if ns == "ask_user":
            continue
        if full_name.startswith(f"{ns}__"):
            return group
    return None


async def execute_builtin(
    full_name: str,
    args: dict[str, Any],
    *,
    access_mode: str = "workspace",
    session_id: str | None = None,
    workspace_dir: str | None = None,
    web_search: bool = True,
) -> str:
    """执行一个内置工具（统一入口）。"""
    group = resolve_tool(full_name)
    if group is None or group.executor is None:
        raise ValueError(f"未注册的内置工具: {full_name}")

    # ask_user 特殊处理（需要 emit 回调，这里调用方直接处理）
    if full_name == "ask_user":
        raise RuntimeError("ask_user 不走此路径，由 local_runtime._ask_user 直接处理")

    kwargs: dict[str, Any] = {"access_mode": access_mode}
    if group.supports_session:
        kwargs["session_id"] = session_id
        kwargs["workspace_dir"] = workspace_dir
    # 联网搜索开关同时约束终端出网：只对 shell 组生效，其余工具不接受该参数
    if group.namespace == "shell":
        kwargs["web_search"] = web_search

    result = group.executor(full_name, args, **kwargs)
    if asyncio.iscoroutine(result):
        result = await result
    return result


def builtin_deny_reason(full_name: str, access_mode: str) -> str | None:
    """按权限预设校验内置工具。"""
    group = resolve_tool(full_name)
    if group is None or group.deny_checker is None:
        return None
    return group.deny_checker(full_name, access_mode)


# 权限预设：只读拦截所有写/执行类工具；工作区内修改拦截高危工具；完全访问不限制
_ACCESS_MODE_LABELS = {"readonly": "只读", "workspace": "工作区内修改", "full": "完全访问"}
_WRITE_TOOL_HINTS = (
    "write", "create", "update", "edit", "set", "put", "post", "patch", "delete",
    "remove", "drop", "truncate", "insert", "upload", "apply", "deploy", "scale",
    "restart", "reboot", "kill", "stop", "start", "exec", "run", "shell", "command",
    "push", "cleanup", "mkdir", "modify",
)
_DANGEROUS_TOOL_HINTS = (
    "delete", "remove", "drop", "truncate", "exec", "shell", "command", "run", "kill",
    "reboot", "restart", "deploy", "scale", "apply", "push", "stop", "start",
)


def access_deny_reason(full_name: str, access_mode: str) -> str | None:
    """按权限预设校验任意工具名（内置 / 插件 / MCP 通用）。

    本地运行时与 MCP 桥接共用这一套规则，保证 SDK 模式与本地模式权限行为一致。
    """
    mode = (access_mode or "workspace").lower()
    if mode == "full":
        return None
    builtin_msg = builtin_deny_reason(full_name, mode)
    if builtin_msg is not None:
        return builtin_msg
    hints = _WRITE_TOOL_HINTS if mode == "readonly" else _DANGEROUS_TOOL_HINTS
    if not any(hint in full_name.lower() for hint in hints):
        return None
    label = _ACCESS_MODE_LABELS.get(mode, mode)
    scope = "写操作/执行类工具" if mode == "readonly" else "高危操作（删除/执行/重启等）"
    return (
        f"无权限：权限预设「{label}」不允许调用 {full_name}（{scope}）。"
        "如需执行，请在输入框下方切换权限预设。"
    )


# ------------------------------------------------------------------ 延迟注册
# 工具组构造已迁移到 providers/tool_*.py（同时以 @capability("tool.*") 进入能力目录）；
# 这里只负责在导入时触发注册，避免循环导入。
def _register_all() -> None:
    from .capabilities.providers.tool_ask_user import register_ask_user
    from .capabilities.providers.tool_fs import register_fs
    from .capabilities.providers.tool_office import register_office
    from .capabilities.providers.tool_shell import register_shell
    from .capabilities.providers.tool_ssh import register_ssh

    register_fs()
    register_office()
    register_ssh()
    register_shell()
    register_ask_user()


_register_all()
