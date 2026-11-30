"""Bing Web Search v7 provider（需订阅密钥）。"""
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
)

PROVIDER_ID = "bing"
LABEL = "Bing Web Search"


@capability(
    f"search.{PROVIDER_ID}",
    kind="search",
    title=LABEL,
    plugin_key="dsh-web-search",
    metadata={
        "provider": PROVIDER_ID,
        "label": LABEL,
        "free": False,
        "requires_api_key": True,
        "requires_base_url": False,
        "api_url": "https://api.bing.microsoft.com/v7.0/search",
        "description": "微软 Bing Web Search v7，需订阅密钥",
    },
)
def search_bing(
    cfg: Any,
    query: str,
    max_results: int,
    include_date: bool,
    *,
    send: SendFunc | None = None,
) -> list[dict[str, Any]]:
    sender = send or _send
    api_key = str(_val(cfg, "api_key", "") or "").strip()
    if not api_key:
        raise WebSearchError("Bing 需要填写 API Key")
    resp = sender(
        LABEL,
        "GET",
        "https://api.bing.microsoft.com/v7.0/search",
        timeout=float(_val(cfg, "timeout_s", DEFAULT_TIMEOUT_S) or DEFAULT_TIMEOUT_S),
        proxy_url=str(_val(cfg, "proxy_url", "") or ""),
        headers={"Ocp-Apim-Subscription-Key": api_key},
        params={"q": query, "count": max_results, "mkt": "zh-CN"},
    )
    data = _read_json(LABEL, resp) or {}
    rows = ((data.get("webPages") or {}).get("value")) or []
    results: list[dict[str, Any]] = []
    for row in rows:
        if len(results) >= max_results:
            break
        if not isinstance(row, dict):
            continue
        item = _result(
            row.get("name"),
            row.get("url"),
            row.get("snippet"),
            PROVIDER_ID,
            str(row.get("dateLastCrawled") or "") if include_date else "",
        )
        if item:
            results.append(item)
    return results
