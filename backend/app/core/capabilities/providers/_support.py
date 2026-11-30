"""搜索 provider 共享工具。

文件名以下划线开头，``discover()`` 会跳过它；仅作为被各 provider 复用的内部模块。
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_S = 20
_MAX_SNIPPET_CHARS = 600
_MAX_RESPONSE_PREVIEW = 300

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

SendFunc = Callable[..., Any]


class WebSearchError(Exception):
    """联网搜索的可读错误（配置缺失 / 鉴权失败 / 网络异常）。"""


def _val(cfg: Any, key: str, default: Any = None) -> Any:
    """兼容 ORM 对象与 dict 的取值。"""
    if isinstance(cfg, dict):
        return cfg.get(key, default)
    return getattr(cfg, key, default)


def normalize_base_url(url: str) -> str:
    value = (url or "").strip().rstrip("/")
    if value and "://" not in value:
        value = f"http://{value}"
    return value


def validate_searxng_base_url(raw: str) -> str:
    base = normalize_base_url(raw)
    if not base:
        raise WebSearchError("SearXNG 需要填写实例地址（base_url）")
    parsed = urlparse(base)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise WebSearchError("SearXNG 实例地址必须是完整的 http(s) URL")
    if parsed.query or parsed.fragment:
        raise WebSearchError("SearXNG 实例地址不能包含查询参数或锚点")
    return base


def _client(timeout: float, proxy_url: str = "") -> httpx.Client:
    kwargs: dict[str, Any] = {
        "timeout": httpx.Timeout(timeout, connect=min(5.0, timeout)),
        "follow_redirects": True,
        "headers": {"User-Agent": USER_AGENT},
    }
    if proxy_url.strip():
        try:
            return httpx.Client(proxy=proxy_url.strip(), **kwargs)
        except TypeError:  # httpx < 0.26
            return httpx.Client(proxies=proxy_url.strip(), **kwargs)
    return httpx.Client(**kwargs)


def _preview(resp: httpx.Response) -> str:
    try:
        text = resp.text or ""
    except Exception:  # noqa: BLE001 - 极端编码问题，降级为空预览  # pragma: no cover
        text = ""
    return re.sub(r"\s+", " ", text).strip()[:_MAX_RESPONSE_PREVIEW]


def _request_error(label: str, resp: httpx.Response) -> WebSearchError:
    detail = _preview(resp)
    if resp.status_code in (401, 403):
        return WebSearchError(f"{label} 鉴权失败（HTTP {resp.status_code}），请检查 API Key 与权限")
    if resp.status_code == 429:
        return WebSearchError(f"{label} 触发限流（HTTP 429），请稍后重试或更换引擎")
    return WebSearchError(f"{label} 返回 HTTP {resp.status_code}: {detail}")


def _send(
    label: str,
    method: str,
    url: str,
    *,
    timeout: float,
    proxy_url: str = "",
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> httpx.Response:
    try:
        with _client(timeout, proxy_url) as client:
            resp = client.request(
                method,
                url,
                headers=headers or {},
                params=params,
                json=body,
            )
    except httpx.TimeoutException as exc:
        raise WebSearchError(
            f"{label} 请求超时（{timeout:.0f}s），请检查网络或调大超时时间"
        ) from exc
    except httpx.HTTPError as exc:
        raise WebSearchError(f"无法连接 {label}: {exc}") from exc
    if resp.status_code >= 400:
        raise _request_error(label, resp)
    return resp


def _read_json(label: str, resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except Exception as exc:  # noqa: BLE001 - 第三方响应格式不可控，统一转为可读错误
        raise WebSearchError(f"{label} 返回非 JSON 内容: {_preview(resp)}") from exc


def _result(
    title: Any,
    url: Any,
    snippet: Any,
    source: str,
    published_at: str = "",
) -> dict[str, Any] | None:
    import html

    title_text = re.sub(r"\s+", " ", html.unescape(str(title or ""))).strip()
    url_text = str(url or "").strip()
    snippet_text = re.sub(r"\s+", " ", html.unescape(str(snippet or ""))).strip()
    if not url_text or not (title_text or snippet_text):
        return None
    item: dict[str, Any] = {
        "title": title_text or url_text,
        "url": url_text,
        "snippet": snippet_text[:_MAX_SNIPPET_CHARS],
        "source": source,
    }
    if published_at:
        item["published_at"] = str(published_at)
    return item
