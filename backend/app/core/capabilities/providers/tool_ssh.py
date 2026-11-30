"""内置工具组 provider：SSH 远程执行（ssh）。"""
from __future__ import annotations

from typing import Any

from ..registry import capability


@capability(
    "tool.ssh",
    kind="tool",
    title="SSH 远程执行",
    plugin_key="dsh-ssh-tools",
    metadata={
        "namespace": "ssh",
        "description": "通过 SSH 在远程主机执行白名单命令",
    },
)
def register_ssh() -> Any:
    """构造并注册 ssh 工具组；工具分发仍由 tool_registry 统一处理。"""
    from ...ssh_tools import SSH_TOOL_SPECS, execute_ssh_tool
    from ...tool_registry import BuiltinToolGroup, register_builtin

    group = BuiltinToolGroup(
        namespace="ssh",
        tool_specs=SSH_TOOL_SPECS,
        executor=lambda full_name, args, *, access_mode="workspace", **kw:
            execute_ssh_tool(full_name, args, access_mode=access_mode),
        deny_checker=lambda full_name, access_mode: None,  # ssh 内部按命令白名单校验
        plugin_key="dsh-ssh-tools",
        capability_prefix="tool.ssh",
    )
    register_builtin(group)
    return group
