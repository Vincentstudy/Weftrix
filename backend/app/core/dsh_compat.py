"""平台插件与 dsh 版本的兼容性检查。

市场插件在 package.json 中通过 ``engines.dsh`` 或
``peerDependencies["@deepseek-ai/dsh"]`` 声明所依赖的 dsh CLI 版本范围。
升级 / 回滚 dsh CLI 前先按目标版本校验这些约束，避免升级后插件无法加载。

支持常见 npm 范围写法：精确版本、``>=``/``>``/``<``/``<=``/``=``、
``^``、``~``、``x``/``*`` 通配、空格或逗号表示的 AND、``||`` 表示的 OR
以及 ``a - b`` 连字符范围；无法解析的范围返回 unknown，不用于阻断升级。
"""
from __future__ import annotations

import re
import time
from typing import Any

from . import dsh_capabilities, plugin_market

_CACHE_TTL = 60.0
_cache: dict[str, Any] = {"target": "", "signature": None, "at": 0.0, "result": None}

_COMPARATOR_RE = re.compile(
    r"^(>=|<=|>|<|=|\^|~)?\s*v?(\d+)"
    r"(?:\.(\d+|x|X|\*))?"
    r"(?:\.(\d+|x|X|\*))?"
    r"(?:-([0-9A-Za-z.-]+))?$"
)
_WILDCARDS = {"", "*", "x", "X", "latest"}


def _key(major: int, minor: int, patch: int, pre: str | None = None) -> tuple:
    text = f"{major}.{minor}.{patch}" + (f"-{pre}" if pre else "")
    parsed = dsh_capabilities.parse_version(text)
    assert parsed is not None
    return parsed


def _check_token(version_key: tuple, token: str) -> bool | None:
    """校验单个比较器；True / False / None（无法解析）。"""
    token = token.strip()
    if token in _WILDCARDS:
        return True
    match = _COMPARATOR_RE.match(token)
    if not match:
        return None
    operator = match.group(1) or "="
    major = int(match.group(2))
    raw_minor, raw_patch, pre = match.group(3), match.group(4), match.group(5)
    wildcard_minor = raw_minor is None or raw_minor in ("x", "X", "*")
    wildcard_patch = raw_patch is None or raw_patch in ("x", "X", "*")
    minor = 0 if wildcard_minor else int(raw_minor)
    patch = 0 if wildcard_patch else int(raw_patch)

    if operator in ("=", "") and wildcard_minor:
        lower, upper = _key(major, 0, 0), _key(major + 1, 0, 0)
        return lower <= version_key < upper
    if operator in ("=", "") and wildcard_patch:
        lower, upper = _key(major, minor, 0), _key(major, minor + 1, 0)
        return lower <= version_key < upper
    if operator == "=":
        return version_key == _key(major, minor, patch, pre)
    if operator == "^":
        lower = _key(major, minor, patch, pre)
        if major > 0 or wildcard_minor:
            upper = _key(major + 1, 0, 0)
        elif minor > 0 or wildcard_patch:
            upper = _key(0, minor + 1, 0)
        else:
            upper = _key(0, 0, patch + 1)
        return lower <= version_key < upper
    if operator == "~":
        lower = _key(major, minor, patch, pre)
        upper = _key(major, minor + 1, 0) if not wildcard_minor else _key(major + 1, 0, 0)
        return lower <= version_key < upper
    bound = _key(major, minor, patch, pre)
    if operator == ">=":
        return version_key >= bound
    if operator == ">":
        return version_key > bound
    if operator == "<":
        return version_key < bound
    if operator == "<=":
        return version_key <= bound
    return None


def _check_clause(version_key: tuple, clause: str) -> bool | None:
    clause = clause.strip()
    if not clause:
        return True
    if " - " in clause:
        low_text, high_text = clause.split(" - ", 1)
        low = dsh_capabilities.parse_version(low_text)
        high = dsh_capabilities.parse_version(high_text)
        if low is None or high is None:
            return None
        return low <= version_key <= high
    unknown = False
    for token in [item for item in re.split(r"[\s,]+", clause) if item]:
        result = _check_token(version_key, token)
        if result is False:
            return False
        if result is None:
            unknown = True
    return None if unknown else True


def satisfies(version: str | None, spec: str | None) -> bool | None:
    """版本是否满足 npm 风格范围；无法解析时返回 None。"""
    version_key = dsh_capabilities.parse_version(version)
    if version_key is None or not (spec or "").strip():
        return None
    spec = (spec or "").strip()
    if spec in _WILDCARDS:
        return True
    results = [_check_clause(version_key, alt) for alt in spec.split("||")]
    if any(result is True for result in results):
        return True
    if any(result is None for result in results):
        return None
    return False


def _declared_range(manifest: dict[str, Any]) -> tuple[str, str]:
    """取插件声明的 dsh 版本约束：优先 engines.dsh，其次 peerDependencies。"""
    engines = manifest.get("engines")
    if isinstance(engines, dict) and engines.get("dsh"):
        return str(engines["dsh"]), "engines.dsh"
    peer = manifest.get("peerDependencies")
    if isinstance(peer, dict) and peer.get("@deepseek-ai/dsh"):
        return str(peer["@deepseek-ai/dsh"]), "peerDependencies"
    return "", ""


def clear_cache() -> None:
    _cache.update({"target": "", "signature": None, "at": 0.0, "result": None})


def _empty(target: str) -> dict[str, Any]:
    return {"target": target, "ok": True, "plugins": [], "incompatible": [], "checked_at": 0.0}


def check(target: str | None) -> dict[str, Any]:
    """校验已安装插件与目标 dsh CLI 版本的兼容性（带缓存）。"""
    target = target or ""
    if not target:
        return _empty("")

    entries = plugin_market.plugin_packages()
    signature = tuple(
        sorted(
            (
                str(entry.get("profile") or ""),
                str(entry.get("name") or ""),
                str(entry.get("spec") or ""),
                str((entry.get("manifest") or {}).get("version") or ""),
            )
            for entry in entries
        )
    )
    now = time.time()
    cached = _cache["result"]
    if (
        cached is not None
        and _cache["target"] == target
        and _cache["signature"] == signature
        and now - float(_cache["at"]) < _CACHE_TTL
    ):
        return cached

    plugins: list[dict[str, Any]] = []
    for entry in entries:
        manifest = entry.get("manifest") or {}
        if not manifest:  # 包实际未安装（例如仅声明了 bundle），跳过
            continue
        required, source = _declared_range(manifest)
        if not required:
            status = "undeclared"
        else:
            result = satisfies(target, required)
            status = "unknown" if result is None else ("compatible" if result else "incompatible")
        plugins.append(
            {
                "name": str(entry.get("name") or ""),
                "profile": str(entry.get("profile") or ""),
                "version": str(manifest.get("version") or entry.get("spec") or ""),
                "required": required,
                "source": source,
                "status": status,
            }
        )

    incompatible = [item["name"] for item in plugins if item["status"] == "incompatible"]
    result = {
        "target": target,
        "ok": not incompatible,
        "plugins": plugins,
        "incompatible": incompatible,
        "checked_at": now,
    }
    _cache.update({"target": target, "signature": signature, "at": now, "result": result})
    return result
