"""DuckDuckGo 搜索 provider（免密钥，默认引擎）。"""
from __future__ import annotations

import logging
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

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

logger = logging.getLogger(__name__)

PROVIDER_ID = "duckduckgo"
LABEL = "DuckDuckGo"


class _DDGParser(HTMLParser):
    """解析 duckduckgo html 端点：result__a / result__snippet。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.titles: list[tuple[str, str]] = []
        self.snippets: list[str] = []
        self._mode: str | None = None
        self._depth = 0
        self._buf: list[str] = []
        self._href = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._mode:
            self._depth += 1
            return
        cls = dict(attrs).get("class") or ""
        if tag == "a" and "result__a" in cls:
            self._mode = "title"
            self._href = str(dict(attrs).get("href") or "")
        elif "result__snippet" in cls:
            self._mode = "snippet"
        else:
            return
        self._depth = 1
        self._buf = []

    def handle_data(self, data: str) -> None:
        if self._mode:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if not self._mode:
            return
        self._depth -= 1
        if self._depth > 0:
            return
        text = re.sub(r"\s+", " ", "".join(self._buf)).strip()
        if self._mode == "title" and text:
            self.titles.append((text, self._href))
        elif self._mode == "snippet" and text:
            self.snippets.append(text)
        self._mode = None
        self._buf = []


def _clean_ddg_url(raw: str) -> str:
    value = (raw or "").strip()
    if not value:
        return ""
    parsed = urlparse(value)
    if parsed.hostname == "duckduckgo.com" and parsed.path == "/l/":
        target = parse_qs(parsed.query).get("uddg")
        if target:
            return unquote(target[0])
    if value.startswith("//"):
        return f"https:{value}"
    return value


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
        "api_url": "https://html.duckduckgo.com/html/",
        "description": "免密钥，直接抓取网页结果；境外网络可用，内网不可达时自动回退 Bing",
    },
)
def search_duckduckgo(
    cfg: Any,
    query: str,
    max_results: int,
    include_date: bool,
    *,
    send: SendFunc | None = None,
) -> list[dict[str, Any]]:
    sender = send or _send
    timeout = float(_val(cfg, "timeout_s", DEFAULT_TIMEOUT_S) or DEFAULT_TIMEOUT_S)
    proxy = str(_val(cfg, "proxy_url", "") or "")
    # HTML 端点结果更完整；失败再退回 Instant Answer API（与 WeKnora 一致）
    try:
        resp = sender(
            LABEL,
            "GET",
            "https://html.duckduckgo.com/html/",
            timeout=timeout,
            proxy_url=proxy,
            params={"q": query, "kl": "cn-zh"},
        )
        parser = _DDGParser()
        parser.feed(resp.text or "")
        results: list[dict[str, Any]] = []
        for index, (title, href) in enumerate(parser.titles):
            snippet = parser.snippets[index] if index < len(parser.snippets) else ""
            item = _result(title, _clean_ddg_url(href), snippet, PROVIDER_ID)
            if item:
                results.append(item)
            if len(results) >= max_results:
                break
        if results:
            return results
    except WebSearchError as exc:
        logger.info("[web_search][duckduckgo] html 端点失败，尝试 API 回退: %s", exc)

    resp = sender(
        LABEL,
        "GET",
        "https://api.duckduckgo.com/",
        timeout=timeout,
        proxy_url=proxy,
        params={"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"},
    )
    data = _read_json(LABEL, resp) or {}
    results = []
    abstract_text = str(data.get("AbstractText") or "").strip()
    abstract_url = str(data.get("AbstractURL") or "").strip()
    if abstract_text and abstract_url:
        item = _result(data.get("Heading"), abstract_url, abstract_text, PROVIDER_ID)
        if item:
            results.append(item)
    for topic in data.get("RelatedTopics") or []:
        if len(results) >= max_results:
            break
        if not isinstance(topic, dict):
            continue
        text = str(topic.get("Text") or "").strip()
        first_url = str(topic.get("FirstURL") or "").strip()
        if text and first_url:
            item = _result(text.split("\n", 1)[0], first_url, text, PROVIDER_ID)
            if item:
                results.append(item)
    return results
