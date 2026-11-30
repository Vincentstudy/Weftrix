"""内置工具组 provider：文件工具（fs）。"""
from __future__ import annotations

from typing import Any

from ..registry import capability


@capability(
    "tool.fs",
    kind="tool",
    title="文件工具",
    plugin_key="dsh-fs-tools",
    metadata={
        "namespace": "fs",
        "description": "会话工作区内的文件列举、读取、写入、删除与目录创建",
    },
)
def register_fs() -> Any:
    """构造并注册 fs 工具组；工具分发仍由 tool_registry 统一处理。"""
    from ...tool_registry import BuiltinToolGroup, register_builtin
    from ...workspace_tools import FS_TOOL_SPECS, execute_fs_tool

    group = BuiltinToolGroup(
        namespace="fs",
        tool_specs=FS_TOOL_SPECS,
        executor=lambda full_name, args, *, access_mode="workspace", session_id=None, workspace_dir=None:
            execute_fs_tool(session_id or "", full_name, args, workspace_dir=workspace_dir),
        supports_session=True,
        plugin_key="dsh-fs-tools",
        capability_prefix="tool.fs",
    )
    register_builtin(group)
    return group
