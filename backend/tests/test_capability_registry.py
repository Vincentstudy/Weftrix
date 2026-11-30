"""能力注册中心契约测试。

使用唯一的测试 id 进行登记，不清空全局注册表，避免影响同一进程内
已由真实 provider 注册的能力。
"""
from __future__ import annotations

import itertools

import pytest

from app.core import capabilities
from app.core.capabilities import CapabilitySpec, capability, get, register

_counter = itertools.count()


def _uid(kind: str = "tool") -> str:
    return f"{kind}.test_{next(_counter)}"


def _spec(cap_id: str, kind: str = "tool") -> CapabilitySpec:
    return CapabilitySpec(id=cap_id, kind=kind, title=f"cap {cap_id}")


def test_register_and_get():
    spec = _spec(_uid())
    register(spec)
    assert get(spec.id) is spec
    assert capabilities.has(spec.id)


def test_duplicate_id_raises_and_keeps_original():
    cap_id = _uid()
    original = _spec(cap_id)
    register(original)
    with pytest.raises(ValueError, match="重复注册"):
        register(_spec(cap_id, kind="search"))
    assert get(cap_id) is original


def test_unknown_id_raises_key_error():
    missing = _uid("search")
    with pytest.raises(KeyError, match="未注册的能力"):
        get(missing)
    assert capabilities.get_optional(missing) is None


def test_iter_kind_filters():
    tool_ids = {_uid("tool"), _uid("tool")}
    search_id = _uid("search")
    for cap_id in tool_ids:
        register(_spec(cap_id, kind="tool"))
    register(_spec(search_id, kind="search"))

    registered_tools = {spec.id for spec in capabilities.iter_kind("tool")}
    registered_search = {spec.id for spec in capabilities.iter_kind("search")}
    assert tool_ids <= registered_tools
    assert search_id in registered_search
    assert not (search_id in registered_tools)


def test_decorator_registers_and_returns_target():
    cap_id = _uid("search")

    @capability(cap_id, kind="search", title="演示搜索", plugin_key="dsh-web-search")
    class DemoProvider:
        pass

    spec = get(cap_id)
    assert spec.provider is DemoProvider
    assert spec.plugin_key == "dsh-web-search"
    assert DemoProvider.__name__ == "DemoProvider"


def test_empty_id_rejected():
    with pytest.raises(ValueError, match="不能为空"):
        register(CapabilitySpec(id="", kind="tool", title="x"))


def test_discover_is_idempotent():
    package = capabilities.DEFAULT_PROVIDERS_PACKAGE
    first = capabilities.discover(package)
    second = capabilities.discover(package)
    assert isinstance(first, list)
    assert second == []


def test_real_search_providers_registered():
    """真实 provider 目录可被发现，且 8 个搜索能力均已注册。"""
    capabilities.discover()
    provider_ids = {
        spec.metadata.get("provider")
        for spec in capabilities.iter_kind("search")
        if spec.metadata.get("provider")
    }
    assert {
        "duckduckgo",
        "bing_rss",
        "searxng",
        "tavily",
        "bing",
        "baidu",
        "zhipu",
        "bocha",
    } <= provider_ids


def test_real_platform_capabilities_registered():
    """平台能力全部经注册中心登记，转发层 CAPABILITIES 结构完整且处理器一致。"""
    from app.core import platform_capabilities as pc

    capabilities.discover()
    platform_specs = {spec.id: spec for spec in capabilities.iter_kind("platform")}
    assert platform_specs
    assert set(pc.CAPABILITIES) == set(platform_specs)
    for cap_id, spec in platform_specs.items():
        assert spec.plugin_key, f"{cap_id} 缺少归属插件"
        assert spec.provider is not None
        entry = pc.CAPABILITIES[cap_id]
        assert entry["description"]
        assert entry["parameters"]["type"] == "object"
        assert entry["handler"] is spec.provider


def test_real_tool_capabilities_registered():
    """内置工具组全部以 tool.* 能力登记，并带归属插件。"""
    capabilities.discover()
    real_ids = {"tool.fs", "tool.office", "tool.ssh", "tool.shell", "tool.ask_user"}
    tool_specs = {
        spec.id: spec for spec in capabilities.iter_kind("tool") if spec.id in real_ids
    }
    assert set(tool_specs) == real_ids
    for cap_id, spec in tool_specs.items():
        assert spec.plugin_key, f"{cap_id} 缺少归属插件"
        assert spec.metadata.get("namespace")
