"""联网搜索编排层（严格参考 WeKnora 的 web_search 实现逻辑）。

结构对齐 WeKnora `internal/infrastructure/web_search`：
- Provider 注册表：每种搜索引擎声明「是否需要 API Key / Base URL / 是否免费 / 接口地址」；
- 统一请求：query + max_results + include_date；
- 统一结果：title / url / snippet / source / published_at；
- 统一错误：HTTP 状态码 + 响应预览，鉴权失败给出明确提示；
- 检索后统一做域名黑名单过滤、URL 去重、条数截断。

具体引擎实现已迁移到 ``app/core/capabilities/providers/search_*.py``，
本模块只保留编排、配置与兼容视图（PROVIDERS / _SEARCHERS 由能力注册表生成）。
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

import httpx

from .capabilities import discover as discover_capabilities
from .capabilities import iter_kind
from .capabilities.providers._support import (
    DEFAULT_TIMEOUT_S,
    USER_AGENT,
    WebSearchError,
    _client,
    _preview,
    _read_json,
    _request_error,
    _result,
    _send,
    _val,
    normalize_base_url,
)

logger = logging.getLogger(__name__)

DEFAULT_MAX_RESULTS = 10
MAX_RESULTS_LIMIT = 10
_MAX_SNIPPET_CHARS = 600
_MAX_RESPONSE_PREVIEW = 300

Searcher = Callable[[Any, str, int, bool], list[dict[str, Any]]]


def _load_search_specs() -> list[Any]:
    """发现并返回已注册的搜索能力（幂等）。"""
    discover_capabilities()
    return list(iter_kind("search"))


def _provider_id(spec: Any) -> str:
    metadata = spec.metadata or {}
    return str(metadata.get("provider") or spec.id.split(".", 1)[-1])


def _pick_default_provider() -> str:
    """默认引擎：优先取标记 default=True 的 provider，否则取注册表首个。"""
    specs = _load_search_specs()
    for spec in specs:
        if (spec.metadata or {}).get("default"):
            return _provider_id(spec)
    return _provider_id(specs[0]) if specs else ""


DEFAULT_PROVIDER = _pick_default_provider()


def _build_providers() -> dict[str, dict[str, Any]]:
    """由能力注册表生成 PROVIDERS 视图（字段与旧静态字典保持一致）。"""
    providers: dict[str, dict[str, Any]] = {}
    for spec in _load_search_specs():
        meta = spec.metadata or {}
        providers[_provider_id(spec)] = {
            "label": meta.get("label", spec.title),
            "free": bool(meta.get("free", True)),
            "requires_api_key": bool(meta.get("requires_api_key", False)),
            "requires_base_url": bool(meta.get("requires_base_url", False)),
            "api_url": meta.get("api_url", ""),
            "description": meta.get("description", ""),
            "fallback": bool(meta.get("fallback", False)),
        }
    return providers


def _wrap_provider(spec: Any) -> Searcher:
    """把 provider 实现包装成旧的 ``(cfg, query, max_results, include_date)`` 签名。

    ``_send`` 在调用时从本模块全局读取，保证测试可 monkeypatch ``ws._send``。
    """

    def _run(cfg: Any, query: str, max_results: int, include_date: bool) -> list[dict[str, Any]]:
        return spec.provider(cfg, query, max_results, include_date, send=_send)

    _run.__name__ = f"_search_{_provider_id(spec)}"
    return _run


PROVIDERS: dict[str, dict[str, Any]] = _build_providers()
_SEARCHERS: dict[str, Searcher] = {
    _provider_id(spec): _wrap_provider(spec)
    for spec in _load_search_specs()
    if spec.provider is not None
}


def _build_checkers() -> dict[str, Callable[[Any], str | None]]:
    """收集 provider 自带的配置校验函数（metadata.check）。"""
    checkers: dict[str, Callable[[Any], str | None]] = {}
    for spec in _load_search_specs():
        checker = (spec.metadata or {}).get("check")
        if callable(checker):
            checkers[_provider_id(spec)] = checker
    return checkers


_CHECKERS = _build_checkers()

# 兼容视图：保留旧的 _search_<provider> 名称，供测试与外部调用
for _pid, _fn in _SEARCHERS.items():
    globals()[f"_search_{_pid}"] = _fn


# ---------------------------------------------------------------- 配置与工具
def default_config() -> dict[str, Any]:
    """默认配置：关闭状态，引擎取注册表默认项。"""
    return {
        "enabled": False,
        "provider": DEFAULT_PROVIDER,
        "api_key": "",
        "base_url": "",
        "proxy_url": "",
        "max_results": 5,
        "include_date": False,
        "timeout_s": DEFAULT_TIMEOUT_S,
        "blacklist": [],
    }


def provider_label(provider: str) -> str:
    return (PROVIDERS.get(provider) or {}).get("label", provider)


def mask_api_key(key: str) -> str:
    """密钥掩码：保留前 4 与后 4 位。"""
    value = (key or "").strip()
    if not value:
        return ""
    if len(value) <= 8:
        return "****"
    return f"{value[:4]}****{value[-4:]}"


def config_brief(cfg: Any) -> dict[str, Any]:
    """脱敏配置摘要，供设置页 / 聊天状态接口使用。"""
    provider = str(_val(cfg, "provider", DEFAULT_PROVIDER) or DEFAULT_PROVIDER)
    api_key = str(_val(cfg, "api_key", "") or "")
    try:
        max_results = int(_val(cfg, "max_results", 5) or 5)
    except (TypeError, ValueError):
        max_results = 5
    return {
        "enabled": bool(_val(cfg, "enabled", False)),
        "provider": provider,
        "provider_label": provider_label(provider),
        "base_url": "",
        "has_api_key": bool(api_key),
        "max_results": max_results,
        "configured": _is_configured(
            provider,
            api_key,
            str(_val(cfg, "base_url", "") or ""),
        ),
    }


def _is_configured(provider: str, api_key: str, base_url: str) -> bool:
    meta = PROVIDERS.get(provider)
    if meta is None:
        return False
    if meta["requires_api_key"] and not api_key.strip():
        return False
    if meta["requires_base_url"] and not base_url.strip():
        return False
    return True


def _domain(url: str) -> str:
    try:
        return urlparse(url).hostname or ""
    except ValueError:
        return ""


# 网络不可达时的自动回退链：由 provider 元数据声明（fallback=True），
# 只应包含免密钥、无需实例地址的引擎，核心编排层不出现具体引擎名。
def _fallback_candidates() -> tuple[str, ...]:
    return tuple(pid for pid, meta in PROVIDERS.items() if meta.get("fallback"))


def _is_connectivity_error(exc: BaseException) -> bool:
    """是否为网络连通性失败（DNS / 无路由 / 超时），而非鉴权或响应格式问题。"""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, (httpx.TimeoutException, httpx.TransportError)):
            return True
        current = current.__cause__ or current.__context__
    text = str(exc)
    return "Network is unreachable" in text or "[Errno 101]" in text


def _fallback_search(
    cfg: Any,
    provider: str,
    query: str,
    limit: int,
    with_date: bool,
    error: WebSearchError,
) -> list[dict[str, Any]]:
    """主引擎网络不可达时按元数据声明的回退链换引擎，避免整轮对话失去联网能力。"""
    if not _is_connectivity_error(error):
        raise error
    tried: list[str] = []
    for candidate in _fallback_candidates():
        if candidate == provider:
            continue
        meta = PROVIDERS.get(candidate) or {}
        if meta.get("requires_api_key") or meta.get("requires_base_url"):
            continue
        fn = _SEARCHERS.get(candidate)
        if fn is None:
            continue
        tried.append(provider_label(candidate))
        try:
            rows = fn(cfg, query, limit, with_date)
        except Exception as fb_exc:  # noqa: BLE001 - 备选失败不掩盖原始错误
            logger.warning("联网搜索回退 %s 失败：%s", candidate, fb_exc)
            continue
        logger.warning("联网搜索 %s 网络不可达，已自动回退到 %s", provider, candidate)
        return rows
    if not tried:
        raise error
    raise WebSearchError(f"{error}；已尝试备选引擎（{'、'.join(tried)}）仍失败") from error


def _apply_policy(
    results: list[dict[str, Any]],
    blacklist: list[str],
    max_results: int,
) -> list[dict[str, Any]]:
    """域名黑名单 + URL 去重 + 条数截断（与 WeKnora 一致）。"""
    rules = [str(rule).strip().lower() for rule in blacklist if str(rule).strip()]
    seen: set[str] = set()
    kept: list[dict[str, Any]] = []
    for item in results:
        url = str(item.get("url") or "")
        key = url.split("#", 1)[0].rstrip("/")
        if not key or key in seen:
            continue
        host = _domain(url).lower()
        if host and any(host == rule or host.endswith(f".{rule}") for rule in rules):
            continue
        seen.add(key)
        kept.append(item)
        if len(kept) >= max_results:
            break
    return kept


# ---------------------------------------------------------------- 对外入口
def check_config(cfg: Any) -> None:
    """保存前校验：引擎已注册、必填项齐全、provider 自定义校验通过。"""
    provider = str(_val(cfg, "provider", DEFAULT_PROVIDER) or DEFAULT_PROVIDER).strip().lower()
    meta = PROVIDERS.get(provider)
    if meta is None:
        raise WebSearchError(f"不支持的搜索引擎：{provider}")
    api_key = str(_val(cfg, "api_key", "") or "").strip()
    base_url = str(_val(cfg, "base_url", "") or "").strip()
    if meta["requires_api_key"] and not api_key:
        raise WebSearchError(f"{provider_label(provider)} 需要填写 API Key")
    checker = _CHECKERS.get(provider)
    if checker is not None:
        error = checker(cfg)
        if error:
            raise WebSearchError(error)
    elif meta["requires_base_url"] and not base_url:
        raise WebSearchError(f"{provider_label(provider)} 需要填写实例地址（base_url）")


def search(
    cfg: Any,
    query: str,
    *,
    max_results: int | None = None,
    include_date: bool | None = None,
) -> list[dict[str, Any]]:
    """执行一次联网搜索，返回统一结构的结果列表。"""
    text = (query or "").strip()
    if not text:
        raise WebSearchError("搜索关键词为空")
    provider = str(_val(cfg, "provider", DEFAULT_PROVIDER) or DEFAULT_PROVIDER).strip().lower()
    fn = _SEARCHERS.get(provider)
    if fn is None:
        raise WebSearchError(f"不支持的搜索引擎：{provider}")
    check_config(cfg)

    try:
        limit = int(max_results if max_results is not None else _val(cfg, "max_results", 5) or 5)
    except (TypeError, ValueError):
        limit = 5
    limit = max(1, min(limit, MAX_RESULTS_LIMIT))
    with_date = bool(
        include_date if include_date is not None else _val(cfg, "include_date", False)
    )
    try:
        raw = fn(cfg, text, limit, with_date)
    except WebSearchError as exc:
        raw = _fallback_search(cfg, provider, text, limit, with_date, exc)
    blacklist = _val(cfg, "blacklist", []) or []
    if not isinstance(blacklist, list):
        blacklist = []
    return _apply_policy(raw, blacklist, limit)


def search_with_saved_config(
    db: Any, query: str, max_results: int | None = None
) -> list[dict[str, Any]]:
    """使用数据库中保存的配置检索；未开启时抛错，由调用方决定降级。"""
    cfg = get_config(db)
    if not cfg.enabled:
        raise WebSearchError("联网搜索未开启，请到设置中开启后重试")
    return search(cfg, query, max_results=max_results)


def get_config(db: Any) -> Any:
    """读取单例配置，不存在时创建默认行。"""
    from ..models import WebSearchConfig

    cfg = db.get(WebSearchConfig, "default")
    if cfg is None:
        cfg = WebSearchConfig(id="default")
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def test_connection(cfg: Any, query: str = "") -> dict[str, Any]:
    """设置页「测试连接」：执行一次真实检索并返回样例结果。"""
    started = time.time()
    question = (query or "").strip() or "人工智能 运维 最新进展"
    provider = str(_val(cfg, "provider", DEFAULT_PROVIDER) or DEFAULT_PROVIDER)
    results = search(cfg, question, max_results=3)
    return {
        "ok": True,
        "provider": provider,
        "provider_label": provider_label(provider),
        "query": question,
        "latency_ms": int((time.time() - started) * 1000),
        "total": len(results),
        "results": results,
        "warning": "" if results else "连接成功，但该关键词没有返回结果，可换一个关键词重试",
    }


# 兼容导出：旧代码/测试可能直接引用这些内部工具
__all__ = [
    "DEFAULT_PROVIDER",
    "DEFAULT_MAX_RESULTS",
    "MAX_RESULTS_LIMIT",
    "DEFAULT_TIMEOUT_S",
    "PROVIDERS",
    "USER_AGENT",
    "WebSearchError",
    "_SEARCHERS",
    "_apply_policy",
    "_client",
    "_preview",
    "_read_json",
    "_request_error",
    "_result",
    "_send",
    "_val",
    "check_config",
    "config_brief",
    "default_config",
    "get_config",
    "mask_api_key",
    "normalize_base_url",
    "provider_label",
    "search",
    "search_with_saved_config",
    "test_connection",
]
