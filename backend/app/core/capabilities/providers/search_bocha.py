"""博查 Bocha 搜索 provider（需 API Key）。"""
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

PROVIDER_ID = "bocha"
LABEL = "博查 Bocha"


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
        "api_url": "https://api.bochaai.com/v1/web-search",
        "description": "博查 AI 搜索，返回摘要与发布时间",
    },
)
def search_bocha(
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
        raise WebSearchError("博查需要填写 API Key")
    count = max(1, min(int(max_results), 50))
    resp = sender(
        LABEL,
        "POST",
        "https://api.bochaai.com/v1/web-search",
        timeout=float(_val(cfg, "timeout_s", DEFAULT_TIMEOUT_S) or DEFAULT_TIMEOUT_S),
        proxy_url=str(_val(cfg, "proxy_url", "") or ""),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
        body={"query": query, "freshness": "noLimit", "summary": True, "count": count},
    )
    data = _read_json(LABEL, resp) or {}
    if data.get("code") not in (0, 200, "200", None):
        raise WebSearchError(f"博查 API 返回错误码 {data.get('code')}")
    rows = (((data.get("data") or {}).get("webPages") or {}).get("value")) or []
    results: list[dict[str, Any]] = []
    for row in rows:
        if len(results) >= max_results:
            break
        if not isinstance(row, dict):
            continue
        snippet = row.get("summary") or row.get("snippet")
        item = _result(
            row.get("name"),
            row.get("url"),
            snippet,
            PROVIDER_ID,
            str(row.get("datePublished") or "") if include_date else "",
        )
        if item:
            results.append(item)
    return results
