"""Tavily 搜索 provider（需 API Key）。"""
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

PROVIDER_ID = "tavily"
LABEL = "Tavily"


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
        "api_url": "https://api.tavily.com/search",
        "description": "面向 AI 应用的搜索 API，返回内容质量高",
    },
)
def search_tavily(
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
        raise WebSearchError("Tavily 需要填写 API Key")
    resp = sender(
        LABEL,
        "POST",
        "https://api.tavily.com/search",
        timeout=float(_val(cfg, "timeout_s", DEFAULT_TIMEOUT_S) or DEFAULT_TIMEOUT_S),
        proxy_url=str(_val(cfg, "proxy_url", "") or ""),
        headers={"Content-Type": "application/json"},
        body={"api_key": api_key, "query": query, "max_results": max_results},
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
            str(row.get("published_date") or "") if include_date else "",
        )
        if item:
            results.append(item)
    return results
