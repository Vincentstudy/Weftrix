"""内置工具组 provider：向用户提问（ask_user）。"""
from __future__ import annotations

from typing import Any

from ..registry import capability


@capability(
    "tool.ask_user",
    kind="tool",
    title="向用户提问",
    plugin_key="dsh-ask-user",
    metadata={
        "namespace": "ask_user",
        "description": "缺少关键参数时弹窗向用户提问并等待回答",
    },
)
def register_ask_user() -> Any:
    """构造并注册 ask_user 工具组；规格由 local_runtime.ASK_USER_TOOL_SPEC 提供。"""
    from ...tool_registry import BuiltinToolGroup, register_builtin

    group = BuiltinToolGroup(
        namespace="ask_user",
        tool_specs=[],  # ask_user 的 spec 在 local_runtime.ASK_USER_TOOL_SPEC 里单独定义
        plugin_key="dsh-ask-user",
        capability_prefix="tool.ask_user",
    )
    register_builtin(group)
    return group
