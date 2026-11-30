"""SearXNG 搜索 provider（自建元搜索）。"""
from __future__ import annotations

from typing import Any

from ..registry import capability
from ._support import (
    DEFAULT_TIMEOUT_S,
    SendFunc,
    WebSearchError,
    _read_json,
    _result,
    _send,
    _val,
    validate_searxng_base_url,
)

PROVIDER_ID = "searxng"
LABEL = "SearXNG（自建）"


def check_searxng(cfg: Any) -> str | None:
    """校验 SearXNG 配置：返回错误文案，None 表示可用。"""
    try:
        validate_searxng_base_url(str(_val(cfg, "base_url", "") or ""))
    except WebSearchError as exc:
        return str(exc)
    return None


@capability(
    f"search.{PROVIDER_ID}",
    kind="search",
    title=LABEL,
    plugin_key="dsh-web-search",
    metadata={
        "provider": PROVIDER_ID,
        "label": LABEL,
        "free": True,
        "requires_api_key": False,
        "requires_base_url": True,
        "api_url": "",
        "description": "自建元搜索，需填写实例地址并开启 JSON 输出格式",
        "check": check_searxng,
    },
)
def search_searxng(
    cfg: Any,
    query: str,
    max_results: int,
    include_date: bool,
    *,
    send: SendFunc | None = None,
) -> list[dict[str, Any]]:
    sender = send or _send
    base = validate_searxng_base_url(str(_val(cfg, "base_url", "") or ""))
    timeout = float(_val(cfg, "timeout_s", DEFAULT_TIMEOUT_S) or DEFAULT_TIMEOUT_S)
    resp = sender(
        LABEL,
        "GET",
        f"{base}/search",
        timeout=timeout,
        proxy_url=str(_val(cfg, "proxy_url", "") or ""),
        headers={"Accept": "application/json"},
        params={"q": query, "format": "json", "language": "all"},
    )
    data = _read_json(LABEL, resp) or {}
    results: list[dict[str, Any]] = []
    for row in data.get("results") or []:
        if len(results) >= max_results:
            break
        if not isinstance(row, dict):
            continue
        item = _result(
            row.get("title"),
            row.get("url"),
            row.get("content"),
            PROVIDER_ID,
            str(row.get("publishedDate") or "") if include_date else "",
        )
        if item:
            results.append(item)
    if not results and data.get("unresponsive_engines"):
        raise WebSearchError(
            "SearXNG 上游引擎无响应，请检查实例能否访问外网："
            f"{data.get('unresponsive_engines')}"
        )
    return results
