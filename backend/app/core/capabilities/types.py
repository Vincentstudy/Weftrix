"""能力统一契约：一切皆插件的规格与协议定义。

该模块只放「类型」，不放任何业务实现，供注册中心与各 provider 共享，
避免 types / registry 之间出现循环依赖。
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

# 能力类别（字符串常量而非枚举，便于第三方扩展新类别时不改核心代码）
KIND_PLATFORM = "platform"
KIND_TOOL = "tool"
KIND_SEARCH = "search"
KIND_IM = "im"
KIND_MODEL = "model"
KIND_UI = "ui"
KIND_SKILL = "skill"

CapabilityHandler = Callable[..., Any]


@dataclass(frozen=True)
class CapabilitySpec:
    """一个能力的完整声明。

    ``id`` 全局唯一，命名约定为 ``<kind>.<name>``（如 ``search.bing_rss``）。
    ``provider`` 是进程内的处理函数 / 工厂 / 实现类；纯声明型能力可为 None。
    ``plugin_key`` 指向归属插件，内置能力同样必须有归属插件，保证「同一张插件表」。
    """

    id: str
    kind: str
    title: str
    provider: CapabilityHandler | None = None
    plugin_key: str | None = None
    config_schema: dict[str, Any] = field(default_factory=dict)
    requires_permission: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        """可序列化视图（供 API / 前端消费，不暴露 provider）。"""
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "plugin_key": self.plugin_key,
            "config_schema": self.config_schema,
            "requires_permission": self.requires_permission,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class SearchResult:
    """搜索引擎统一结果结构（对齐现有 web_search 返回字段）。"""

    title: str
    url: str
    snippet: str = ""
    source: str = ""
    published_at: str | None = None


@runtime_checkable
class SearchProvider(Protocol):
    """搜索 provider 协议。

    新引擎只需实现本协议并以 ``@capability("search.<id>", kind="search")`` 注册，
    核心编排（web_search.search）不再感知具体引擎。
    """

    id: str
    label: str
    free: bool
    requires_api_key: bool
    requires_base_url: bool

    def check(self, config: dict[str, Any]) -> str | None:
        """校验配置；返回错误文案，None 表示可用。"""
        ...

    async def search(
        self,
        query: str,
        *,
        max_results: int,
        include_date: bool,
        config: dict[str, Any],
    ) -> list[SearchResult]:
        """执行检索。"""
        ...
