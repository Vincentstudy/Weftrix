"""内置工具组 provider：Office 文档工具（office）。"""
from __future__ import annotations

from typing import Any

from ..registry import capability


@capability(
    "tool.office",
    kind="tool",
    title="Office 文档工具",
    plugin_key="dsh-office-tools",
    metadata={
        "namespace": "office",
        "description": "生成与读取 Word、Excel、PPT 等办公文档",
    },
)
def register_office() -> Any:
    """构造并注册 office 工具组；工具分发仍由 tool_registry 统一处理。"""
    from ...office_tools import OFFICE_TOOL_SPECS, execute_office_tool
    from ...tool_registry import BuiltinToolGroup, register_builtin

    group = BuiltinToolGroup(
        namespace="office",
        tool_specs=OFFICE_TOOL_SPECS,
        executor=lambda full_name, args, *, access_mode="workspace", session_id=None, workspace_dir=None:
            execute_office_tool(session_id or "", full_name, args, workspace_dir=workspace_dir),
        supports_session=True,
        plugin_key="dsh-office-tools",
        capability_prefix="tool.office",
    )
    register_builtin(group)
    return group
