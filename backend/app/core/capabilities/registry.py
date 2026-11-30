"""能力注册中心：全平台唯一的能力登记与发现入口。

扩展方式（唯一允许）：在 ``app/core/capabilities/providers/`` 下新增模块，
用 ``@capability`` 装饰器声明并注册，无需修改核心分发代码。
"""
from __future__ import annotations

import importlib
import logging
import pkgutil
from collections.abc import Iterator
from typing import Any

from .types import CapabilitySpec

logger = logging.getLogger(__name__)

DEFAULT_PROVIDERS_PACKAGE = "app.core.capabilities.providers"

_REGISTRY: dict[str, CapabilitySpec] = {}
_DISCOVERED: set[str] = set()


def register(spec: CapabilitySpec) -> CapabilitySpec:
    """注册一个能力；重复 id 直接报错，避免静默覆盖。"""
    if not spec.id:
        raise ValueError("能力 id 不能为空")
    if spec.id in _REGISTRY:
        existing = _REGISTRY[spec.id]
        raise ValueError(f"能力 id 重复注册: {spec.id}（已存在 kind={existing.kind}）")
    _REGISTRY[spec.id] = spec
    return spec


def get(capability_id: str) -> CapabilitySpec:
    """按 id 取能力；不存在时抛 KeyError（调用方可转 400/404）。"""
    try:
        return _REGISTRY[capability_id]
    except KeyError:
        raise KeyError(f"未注册的能力: {capability_id}") from None


def get_optional(capability_id: str) -> CapabilitySpec | None:
    return _REGISTRY.get(capability_id)


def has(capability_id: str) -> bool:
    return capability_id in _REGISTRY


def iter_kind(kind: str) -> Iterator[CapabilitySpec]:
    """按类别迭代（返回快照，避免迭代中修改注册表）。"""
    for spec in list(_REGISTRY.values()):
        if spec.kind == kind:
            yield spec


def all_specs() -> list[CapabilitySpec]:
    return list(_REGISTRY.values())


def ids() -> list[str]:
    return list(_REGISTRY)


def clear() -> None:
    """清空注册表与发现缓存（仅供测试使用）。"""
    _REGISTRY.clear()
    _DISCOVERED.clear()


def capability(
    capability_id: str,
    *,
    kind: str,
    title: str,
    plugin_key: str | None = None,
    config_schema: dict[str, Any] | None = None,
    requires_permission: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> Any:
    """装饰器：把被装饰对象（函数 / 类）注册为一个能力，并原样返回。"""

    def decorator(target: Any) -> Any:
        register(
            CapabilitySpec(
                id=capability_id,
                kind=kind,
                title=title,
                provider=target if callable(target) else None,
                plugin_key=plugin_key,
                config_schema=config_schema or {},
                requires_permission=requires_permission,
                metadata=metadata or {},
            )
        )
        return target

    return decorator


def discover(package: str = DEFAULT_PROVIDERS_PACKAGE, *, force: bool = False) -> list[str]:
    """导入 providers 包下所有子模块，触发模块内 ``@capability`` 注册。

    幂等：同一包只发现一次（``force=True`` 可重新导入已缓存模块）。
    返回本次新导入的模块全名列表。
    """
    if not force and package in _DISCOVERED:
        return []

    try:
        pkg = importlib.import_module(package)
    except ModuleNotFoundError:
        # providers 目录尚未建立时静默跳过，保持向后兼容
        _DISCOVERED.add(package)
        return []

    pkg_path = getattr(pkg, "__path__", None)
    if pkg_path is None:
        _DISCOVERED.add(package)
        return []

    imported: list[str] = []
    for module_info in pkgutil.iter_modules(pkg_path):
        if module_info.name.startswith("_"):
            continue
        full_name = f"{package}.{module_info.name}"
        try:
            importlib.import_module(full_name)
        except Exception:  # noqa: BLE001 - 单个 provider 故障不应阻断整体启动
            logger.warning("能力模块导入失败: %s", full_name, exc_info=True)
            continue
        imported.append(full_name)

    _DISCOVERED.add(package)
    return imported
