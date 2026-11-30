"""内置工具组 provider：终端命令（shell）。"""
from __future__ import annotations

from typing import Any

from ..registry import capability


@capability(
    "tool.shell",
    kind="tool",
    title="终端命令",
    plugin_key="dsh-shell-tools",
    metadata={
        "namespace": "shell",
        "description": "在工作区执行本地终端命令，受联网搜索与权限预设约束",
    },
)
def register_shell() -> Any:
    """构造并注册 shell 工具组；工具分发仍由 tool_registry 统一处理。"""
    from ...shell_tools import SHELL_TOOL_SPECS, execute_shell_tool
    from ...tool_registry import BuiltinToolGroup, register_builtin

    group = BuiltinToolGroup(
        namespace="shell",
        tool_specs=SHELL_TOOL_SPECS,
        executor=lambda full_name, args, *, access_mode="workspace", web_search=True, **kw:
            execute_shell_tool(full_name, args, access_mode=access_mode, web_search=web_search),
        deny_checker=lambda full_name, access_mode: None,  # shell 内部按命令白名单校验
        plugin_key="dsh-shell-tools",
        capability_prefix="tool.shell",
    )
    register_builtin(group)
    return group
