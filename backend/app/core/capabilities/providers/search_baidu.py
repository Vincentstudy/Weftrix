"""百度千帆 AI 搜索 provider（需 API Key）。"""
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

PROVIDER_ID = "baidu"
LABEL = "百度 AI 搜索"


def _baidu_query(query: str) -> str:
    """百度文档限制 72 个「查询单位」，中日韩字符按 2 计。"""
    text = (query or "").strip()
    used = 0
    kept: list[str] = []
    for char in text:
        width = 1 if ord(char) <= 127 else 2
        if used + width > 72:
            break
        kept.append(char)
        used += width
    return "".join(kept)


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
        "api_url": "https://qianfan.baidubce.com/v2/ai_search/web_search",
        "description": "百度千帆 AI 搜索，需千帆 API Key",
    },
)
def search_baidu(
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
        raise WebSearchError("百度 AI 搜索需要填写千帆 API Key")
    prepared = _baidu_query(query)
    if not prepared:
        raise WebSearchError("搜索关键词为空")
    count = max(1, min(int(max_results), 50))
    resp = sender(
        LABEL,
        "POST",
        "https://qianfan.baidubce.com/v2/ai_search/web_search",
        timeout=float(_val(cfg, "timeout_s", DEFAULT_TIMEOUT_S) or DEFAULT_TIMEOUT_S),
        proxy_url=str(_val(cfg, "proxy_url", "") or ""),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        body={
            "messages": [{"role": "user", "content": prepared}],
            "search_source": "baidu_search_v2",
            "resource_type_filter": [{"type": "web", "top_k": count}],
        },
    )
    data = _read_json(LABEL, resp) or {}
    if int(data.get("code") or 0) != 0:
        raise WebSearchError(f"百度 AI 搜索错误（code {data.get('code')}）：{data.get('message')}")
    results: list[dict[str, Any]] = []
    for row in data.get("references") or []:
        if len(results) >= max_results:
            break
        if not isinstance(row, dict):
            continue
        item = _result(
            row.get("title"),
            row.get("url"),
            row.get("content"),
            PROVIDER_ID,
            str(row.get("date") or "") if include_date else "",
        )
        if item:
            results.append(item)
    return results
