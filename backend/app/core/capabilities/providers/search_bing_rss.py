"""Bing RSS 搜索 provider（免密钥，国内网络通常可达）。"""
from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from typing import Any

from ..registry import capability
from ._support import (
    DEFAULT_TIMEOUT_S,
    SendFunc,
    WebSearchError,
    _preview,
    _result,
    _send,
    _val,
)

PROVIDER_ID = "bing_rss"
LABEL = "Bing 网页搜索（免 Key）"

# Bing 偶发返回 200 空响应（实测快速连续请求时约 1/6 概率），属于瞬时行为：
# 稍后重试即可恢复。第二次请求换 mkt/setlang，避免命中同一条异常缓存。
_MAX_ATTEMPTS = 2
_RETRY_DELAY_S = 0.5


def _describe(resp: Any) -> str:
    """描述响应概况（状态码 / 内容类型 / 字节数），用于排障。"""
    status = getattr(resp, "status_code", 0)
    headers = getattr(resp, "headers", None) or {}
    content_type = str(headers.get("content-type") or "").split(";")[0].strip()
    size = len(getattr(resp, "text", "") or "")
    return f"HTTP {status}, {content_type or '未知类型'}, {size} 字节"


def _request(
    sender: SendFunc,
    cfg: Any,
    query: str,
    max_results: int,
    timeout: float,
    attempt: int,
) -> Any:
    params: dict[str, Any] = {"format": "rss", "q": query, "count": max_results}
    if attempt:
        params.update({"mkt": "zh-CN", "setlang": "zh-Hans"})
    return sender(
        LABEL,
        "GET",
        "https://www.bing.com/search",
        timeout=timeout,
        proxy_url=str(_val(cfg, "proxy_url", "") or ""),
        headers={"Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.8"},
        params=params,
    )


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
        "requires_base_url": False,
        "api_url": "https://www.bing.com/search?format=rss",
        "description": "抓取 Bing RSS 结果，无需密钥；内网无法访问 DuckDuckGo 时首选",
        "default": True,
        "fallback": True,
    },
)
def search_bing_rss(
    cfg: Any,
    query: str,
    max_results: int,
    include_date: bool,
    *,
    send: SendFunc | None = None,
) -> list[dict[str, Any]]:
    """抓取 Bing 的 RSS 搜索结果，返回标准 RSS 2.0。"""
    sender = send or _send
    timeout = float(_val(cfg, "timeout_s", DEFAULT_TIMEOUT_S) or DEFAULT_TIMEOUT_S)
    resp: Any = None
    error: ET.ParseError | None = None
    for attempt in range(_MAX_ATTEMPTS):
        if attempt:
            time.sleep(_RETRY_DELAY_S)
        resp = _request(sender, cfg, query, max_results, timeout, attempt)
        try:
            root = ET.fromstring(resp.text or "")
        except ET.ParseError as exc:
            error = exc
            continue
        results: list[dict[str, Any]] = []
        for node in root.iter("item"):
            item = _result(
                node.findtext("title"),
                node.findtext("link"),
                node.findtext("description"),
                PROVIDER_ID,
                (node.findtext("pubDate") or "") if include_date else "",
            )
            if item:
                results.append(item)
            if len(results) >= max_results:
                break
        return results
    detail = _describe(resp)
    retried = f"已重试 {_MAX_ATTEMPTS - 1} 次"
    if not (getattr(resp, "text", "") or "").strip():
        raise WebSearchError(
            f"{LABEL} 返回空内容（{detail}，{retried}），请稍后重试或到设置中更换搜索引擎"
        ) from error
    raise WebSearchError(
        f"{LABEL} 返回内容无法解析为 RSS（{detail}，{retried}）: {_preview(resp)}"
    ) from error
