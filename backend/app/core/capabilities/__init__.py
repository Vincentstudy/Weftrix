"""能力注册中心公共出口。

用法：
    from app.core.capabilities import capability, get, iter_kind, discover

    @capability("search.example", kind="search", title="示例引擎", plugin_key="dsh-web-search")
    class ExampleProvider: ...
"""
from __future__ import annotations

from .registry import (
    DEFAULT_PROVIDERS_PACKAGE,
    all_specs,
    capability,
    clear,
    discover,
    get,
    get_optional,
    has,
    ids,
    iter_kind,
    register,
)
from .types import (
    KIND_IM,
    KIND_MODEL,
    KIND_PLATFORM,
    KIND_SEARCH,
    KIND_SKILL,
    KIND_TOOL,
    KIND_UI,
    CapabilitySpec,
    SearchProvider,
    SearchResult,
)

__all__ = [
    "DEFAULT_PROVIDERS_PACKAGE",
    "KIND_IM",
    "KIND_MODEL",
    "KIND_PLATFORM",
    "KIND_SEARCH",
    "KIND_SKILL",
    "KIND_TOOL",
    "KIND_UI",
    "CapabilitySpec",
    "SearchProvider",
    "SearchResult",
    "all_specs",
    "capability",
    "clear",
    "discover",
    "get",
    "get_optional",
    "has",
    "ids",
    "iter_kind",
    "register",
]
