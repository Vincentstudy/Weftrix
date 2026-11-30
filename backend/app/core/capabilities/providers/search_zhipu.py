"""智谱 Web Search provider（需 API Key）。"""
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

PROVIDER_ID = "zhipu"
LABEL = "智谱 Web Search"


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
        "api_url": "https://open.bigmodel.cn/api/paas/v4/web_search",
        "description": "智谱开放平台独立 Web Search API",
    },
)
def search_zhipu(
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
        raise WebSearchError("智谱 Web Search 需要填写 API Key")
    prepared = "".join(list((query or "").strip())[:70])
    if not prepared:
        raise WebSearchError("搜索关键词为空")
    count = max(1, min(int(max_results), 50))
    resp = sender(
        LABEL,
        "POST",
        "https://open.bigmodel.cn/api/paas/v4/web_search",
        timeout=float(_val(cfg, "timeout_s", DEFAULT_TIMEOUT_S) or DEFAULT_TIMEOUT_S),
        proxy_url=str(_val(cfg, "proxy_url", "") or ""),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        body={
            "search_query": prepared,
            "search_engine": "search_std",
            "search_intent": False,
            "count": count,
            "content_size": "medium",
        },
    )
    data = _read_json(LABEL, resp) or {}
    error = data.get("error") or {}
    if error.get("code") or error.get("message"):
        raise WebSearchError(f"智谱 API 错误（{error.get('code')}）：{error.get('message')}")
    results: list[dict[str, Any]] = []
    for row in data.get("search_result") or []:
        if len(results) >= max_results:
            break
        if not isinstance(row, dict):
            continue
        item = _result(
            row.get("title"),
            row.get("link"),
            row.get("content"),
            PROVIDER_ID,
            str(row.get("publish_date") or "") if include_date else "",
        )
        if item:
            results.append(item)
    return results
