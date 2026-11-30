"""联网搜索：配置 API、引擎注册、策略过滤与插件能力测试。

参考 WeKnora 的行为：provider 注册表 + 统一结果 + 黑名单去重 + 条数截断。
真实 HTTP 调用在测试中被替换为假数据，避免依赖外网。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest


def _reset_config(client, **overrides):
    payload = {
        "enabled": False,
        "provider": "duckduckgo",
        "api_key": "",
        "base_url": "",
        "proxy_url": "",
        "max_results": 5,
        "include_date": False,
        "timeout_s": 20,
        "blacklist": [],
    }
    payload.update(overrides)
    resp = client.put("/api/web-search/config", json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_providers_registry(client):
    resp = client.get("/api/web-search/providers")
    assert resp.status_code == 200, resp.text
    providers = {item["provider"]: item for item in resp.json()}
    assert "duckduckgo" in providers
    assert providers["duckduckgo"]["free"] is True
    assert providers["duckduckgo"]["requires_api_key"] is False
    assert "bing_rss" in providers
    assert providers["bing_rss"]["requires_api_key"] is False
    assert providers["searxng"]["requires_base_url"] is True
    for key in ("tavily", "bing", "baidu", "zhipu", "bocha"):
        assert providers[key]["requires_api_key"] is True


def test_config_roundtrip_masks_api_key(client):
    saved = _reset_config(client, enabled=True, provider="tavily", api_key="tvly-secret-123456")
    assert saved["provider"] == "tavily"
    assert saved["api_key"] == "tvly****3456"
    assert saved["has_api_key"] is True
    assert saved["configured"] is True

    # 掩码原样回传：沿用已保存密钥，不被覆盖
    resp = client.put(
        "/api/web-search/config",
        json={
            "enabled": True,
            "provider": "tavily",
            "api_key": saved["api_key"],
            "base_url": "",
            "proxy_url": "",
            "max_results": 7,
            "include_date": True,
            "timeout_s": 25,
            "blacklist": ["example.com"],
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["has_api_key"] is True
    assert data["api_key"] == "tvly****3456"
    assert data["max_results"] == 7
    assert data["blacklist"] == ["example.com"]
    _reset_config(client)


@pytest.mark.parametrize(
    "payload, keyword",
    [
        ({"provider": "searxng", "base_url": ""}, "SearXNG"),
        ({"provider": "not-exist"}, "不支持"),
    ],
)
def test_config_validation(client, payload, keyword):
    body = {
        "enabled": False,
        "provider": "duckduckgo",
        "api_key": "",
        "base_url": "",
        "proxy_url": "",
        "max_results": 5,
        "include_date": False,
        "timeout_s": 20,
        "blacklist": [],
    }
    body.update(payload)
    resp = client.put("/api/web-search/config", json=body)
    assert resp.status_code == 400, resp.text
    assert keyword in resp.json()["detail"]
    _reset_config(client)


def test_check_config_requires_credentials():
    from app.core.web_search import WebSearchError, check_config

    with pytest.raises(WebSearchError):
        check_config({"provider": "tavily", "api_key": "", "base_url": ""})
    with pytest.raises(WebSearchError):
        check_config({"provider": "searxng", "api_key": "", "base_url": "ftp://host"})
    check_config({"provider": "duckduckgo", "api_key": "", "base_url": ""})


def test_policy_filters_blacklist_and_deduplicates():
    from app.core.web_search import _apply_policy

    results = [
        {"title": "A", "url": "https://good.com/a", "snippet": "a", "source": "x"},
        {"title": "A2", "url": "https://good.com/a/", "snippet": "dup", "source": "x"},
        {"title": "B", "url": "https://ads.example.com/b", "snippet": "b", "source": "x"},
        {"title": "C", "url": "https://example.com/c", "snippet": "c", "source": "x"},
        {"title": "D", "url": "https://other.com/d", "snippet": "d", "source": "x"},
        {"title": "E", "url": "https://other.com/e", "snippet": "e", "source": "x"},
    ]
    kept = _apply_policy(results, ["example.com"], 3)
    assert [item["url"] for item in kept] == [
        "https://good.com/a",
        "https://other.com/d",
        "https://other.com/e",
    ]


def test_search_dispatch_uses_normalized_results(monkeypatch):
    from app.core import web_search as ws

    fetched: list[tuple[str, int, bool]] = []

    def fake_search(cfg, query, limit, include_date):
        fetched.append((query, limit, include_date))
        return [
            {"title": f"结果{i}", "url": f"https://site{i}.com/p", "snippet": "s", "source": "fake"}
            for i in range(10)
        ]

    monkeypatch.setitem(ws._SEARCHERS, "duckduckgo", fake_search)
    cfg = {
        "provider": "duckduckgo",
        "api_key": "",
        "base_url": "",
        "max_results": 4,
        "include_date": False,
        "timeout_s": 10,
        "blacklist": ["site2.com"],
    }
    results = ws.search(cfg, "  AIOps  ", max_results=6)
    assert fetched == [("AIOps", 6, False)]
    assert len(results) == 6  # site2 被黑名单剔除后仍取满 6 条
    assert all("site2.com" not in item["url"] for item in results)

    with pytest.raises(ws.WebSearchError):
        ws.search(cfg, "   ")


def test_test_endpoint_returns_samples(client, monkeypatch):
    from app.core import web_search as ws

    def fake_search(cfg, query, *, max_results=None, include_date=None):
        return [
            {
                "title": f"{query} 示例",
                "url": "https://example.org/1",
                "snippet": "摘要",
                "source": "duckduckgo",
            }
        ]

    monkeypatch.setattr(ws, "search", fake_search)
    resp = client.post(
        "/api/web-search/test",
        json={
            "provider": "duckduckgo",
            "api_key": "",
            "base_url": "",
            "proxy_url": "",
            "timeout_s": 10,
            "max_results": 3,
            "query": "向量数据库",
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is True
    assert data["total"] == 1
    assert data["results"][0]["url"] == "https://example.org/1"
    assert data["provider"] == "duckduckgo"


def test_chat_status_reflects_config(client):
    # 开关状态与插件启停一致：先关闭再看状态
    assert client.put("/api/chat/web-search/state", json={"enabled": False}).status_code == 200
    resp = client.get("/api/chat/web-search/status")
    assert resp.status_code == 200, resp.text
    assert resp.json()["enabled"] is False

    _reset_config(client, enabled=True, provider="duckduckgo")
    assert client.put("/api/chat/web-search/state", json={"enabled": True}).status_code == 200
    resp = client.get("/api/chat/web-search/status")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["enabled"] is True
    assert data["provider"] == "duckduckgo"
    assert data["provider_label"] == "DuckDuckGo"
    _reset_config(client)


def test_plugin_and_capability_registered(monkeypatch):
    from app.core import platform_capabilities as pc
    from app.core import web_search as ws
    from app.core.builtin_plugins import BUILTIN_PLUGINS

    plugin = next((item for item in BUILTIN_PLUGINS if item["key"] == "dsh-web-search"), None)
    assert plugin is not None
    names = {tool["name"] for tool in plugin["tools"]}
    assert names == {"web_search", "web_search_status"}
    assert "web_search" in pc.CAPABILITIES

    # 能力层：把真实检索替换为假数据，验证返回结构与错误降级
    monkeypatch.setattr(
        ws,
        "search_with_saved_config",
        lambda db, query, max_results=None: [
            {"title": "T", "url": "https://a.b/c", "snippet": "S", "source": "fake"}
        ],
    )
    payload = json.loads(pc.dispatch("web_search", {"query": "故障"}))
    assert payload["ok"] is True
    assert payload["total"] == 1

    def boom(db, query, max_results=None):
        raise ws.WebSearchError("未配置")

    monkeypatch.setattr(ws, "search_with_saved_config", boom)
    payload = json.loads(pc.dispatch("web_search", {"query": "故障"}))
    assert payload["ok"] is False
    assert "未配置" in payload["error"]


def test_prompt_injection_mentions_sources():
    from app.core.run_manager import _web_context_prompt

    prompt = _web_context_prompt(
        [
            {
                "title": "Kubernetes 1.32 发布",
                "url": "https://k8s.io/blog/1-32",
                "snippet": "新特性说明",
                "published_at": "2026-01-02T00:00:00Z",
            }
        ]
    )
    assert "https://k8s.io/blog/1-32" in prompt
    assert "2026-01-02" in prompt
    assert "[标题](URL)" in prompt


# ---------------------------------------------------------------- 内置 web 工具联动
def _context(**overrides):
    from app.core.dsh_runtime import ModelParams, RuntimeContext

    mp = overrides.pop(
        "mp",
        ModelParams(
            provider="custom",
            model="qwen3.8-27b",
            base_url="http://10.0.0.1:8000/v1",
            api_key="sk-test",
        ),
    )
    # 非 DeepSeek 路由内置搜索需要独立的 DeepSeek Search 凭据
    overrides.setdefault("deepseek_search_key", "sk-deepseek-search")
    return RuntimeContext(model_params=mp, **overrides)


def _patch_text(paths: tuple[str, ...]) -> str:
    return "\n".join(Path(p).read_text(encoding="utf-8") for p in paths)


def test_builtin_web_search_requires_version(monkeypatch):
    from app.core import dsh_capabilities as cap

    monkeypatch.setattr(cap, "cli_available", lambda: True)
    monkeypatch.setattr(cap, "cli_version", lambda refresh=False: "0.2.2-rc.4")
    assert cap.builtin_web_search_available() is False

    monkeypatch.setattr(cap, "cli_version", lambda refresh=False: "0.2.2-rc.5")
    assert cap.builtin_web_search_available() is True


def test_web_search_provider_routing():
    from app.core.dsh_runtime import ModelParams, sdk_provider_name, web_search_provider_name

    deepseek = ModelParams(
        provider="deepseek-official",
        model="deepseek-v4-flash",
        base_url="https://api.deepseek.com",
        api_key="sk-test",
    )
    # DeepSeek 路由即使填了 base_url + api_key 也不能降级为 custom
    assert sdk_provider_name(deepseek) == "deepseek-official"
    assert web_search_provider_name(deepseek) == "deepseek-official"

    other = ModelParams(
        provider="dashscope",
        model="qwen3.8-27b",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        api_key="sk-test",
    )
    assert sdk_provider_name(other) == "custom"
    assert web_search_provider_name(other) == "deepseek-search-api"


def test_sdk_web_patch_follows_toggle(monkeypatch):
    from app.core import dsh_runtime as rt

    monkeypatch.setattr(rt, "bridge_enabled", lambda ctx: False)
    monkeypatch.setattr(rt, "builtin_web_search_usable", lambda: True)

    ctx = _context(web_search=True)
    paths, env = rt._sdk_patches(ctx, "s1")
    text = _patch_text(paths)
    assert "search: true" in text
    assert "fetch: true" in text
    assert "searchProvider: deepseek-search-api" in text
    assert "fetchProvider: http" in text
    # 非 DeepSeek 路由必须固定官方端点，不能用当前模型的 base URL 拼 /v1/tools/search
    assert "searchBaseURL: https://api.deepseek.com/v1/tools" in text
    assert "searchApiKeyEnv: AIOPS_DEEPSEEK_SEARCH_KEY" in text
    assert env["AIOPS_DEEPSEEK_SEARCH_KEY"] == "sk-deepseek-search"

    ctx.web_search = False
    paths, _ = rt._sdk_patches(ctx, "s1")
    text = _patch_text(paths)
    assert "search: false" in text
    assert "fetch: false" in text
    assert "searchProvider" not in text


def test_builtin_search_requires_credentials(monkeypatch):
    from app.core import dsh_runtime as rt

    monkeypatch.setattr(rt, "builtin_web_search_usable", lambda: True)
    # 缺少 DeepSeek Search Key 时不得声称内置可用，否则 dsh 会撤下 web_search
    ctx = _context(web_search=True, deepseek_search_key="")
    assert rt.builtin_web_search_ready(ctx) is False
    assert rt.builtin_web_in_use(ctx) is False
    # 有 Key 时恢复
    ctx.deepseek_search_key = "sk-deepseek-search"
    assert rt.builtin_web_search_ready(ctx) is True
    assert rt.builtin_web_in_use(ctx) is True


def test_deepseek_model_patch_uses_server_side_search(monkeypatch):
    from app.core import dsh_runtime as rt

    monkeypatch.setattr(rt, "bridge_enabled", lambda ctx: False)
    monkeypatch.setattr(rt, "builtin_web_search_usable", lambda: True)

    ctx = _context(
        mp=rt.ModelParams(provider="deepseek-official", model="deepseek-v4-flash", api_key="sk-ds"),
        web_search=True,
    )
    paths, env = rt._sdk_patches(ctx, "s1")
    text = _patch_text(paths)
    assert "searchProvider: deepseek-official" in text
    # DeepSeek 路由走服务端搜索，不需要额外注入 Search API 凭据
    assert "AIOPS_DEEPSEEK_SEARCH_KEY" not in env


def test_fingerprint_changes_with_web_toggle(monkeypatch):
    from app.core import dsh_runtime as rt

    monkeypatch.setattr(rt, "bridge_enabled", lambda ctx: False)
    monkeypatch.setattr(rt.dsh_capabilities, "cli_version", lambda refresh=False: "0.2.2-rc.5")

    off = rt._sdk_fingerprint(_context(web_search=False), "s1")
    on = rt._sdk_fingerprint(_context(web_search=True), "s1")
    assert off != on


def test_builtin_web_in_use_skips_chat(monkeypatch):
    from app.core import dsh_runtime as rt

    monkeypatch.setattr(rt, "builtin_web_search_usable", lambda: True)
    assert rt.builtin_web_in_use(_context(web_search=True, mode="agent")) is True
    assert rt.builtin_web_in_use(_context(web_search=True, mode="chat")) is False
    assert rt.builtin_web_in_use(_context(web_search=False, mode="agent")) is False


def test_platform_web_plugin_tools_hidden_when_builtin(monkeypatch):
    from app.core import dsh_runtime as rt

    def _spec(name):
        return {"type": "function", "function": {"name": name}}

    monkeypatch.setattr(rt, "builtin_web_search_usable", lambda: True)
    ctx = _context(
        web_search=True,
        mode="agent",
        plugin_tools=(
            _spec("plugin__dsh-web-search__web_search"),
            _spec("plugin__other__do_thing"),
        ),
    )
    rt.strip_platform_web_plugin_tools(ctx)
    assert [s["function"]["name"] for s in ctx.plugin_tools] == ["plugin__other__do_thing"]

    # 开关关闭时平台 web 插件工具与指令也必须撤下，避免「没开联网搜索也能搜」
    off = _context(
        web_search=False,
        mode="agent",
        plugin_tools=(
            _spec("plugin__dsh-web-search__web_search"),
            _spec("plugin__other__do_thing"),
        ),
        plugin_prompt="【插件：联网搜索（dsh-web-search v1.0.0）】\n请先搜索\n\n【插件：其他（other v1.0.0）】\n保持原样",
    )
    rt.strip_platform_web_plugin_tools(off)
    assert [s["function"]["name"] for s in off.plugin_tools] == ["plugin__other__do_thing"]
    assert "dsh-web-search" not in off.plugin_prompt
    assert "other" in off.plugin_prompt


def test_shell_network_guard_blocks_when_web_search_off():
    """开关关闭时终端外网访问必须被拒绝，回环地址与普通命令不受影响。"""
    import asyncio

    from app.core.shell_tools import _network_deny_reason, execute_shell_tool

    assert _network_deny_reason("curl https://www.bing.com/search?q=ai") is not None
    assert _network_deny_reason('Invoke-WebRequest "https://example.com/a"') is not None
    assert _network_deny_reason("curl -I http://127.0.0.1:8000/api/health") is None
    assert _network_deny_reason("echo hello") is None

    with pytest.raises(PermissionError):
        asyncio.run(
            execute_shell_tool(
                "shell__exec", {"command": "curl https://example.com"}, web_search=False
            )
        )
    # 非联网命令在关闭状态下仍可执行
    out = asyncio.run(
        execute_shell_tool("shell__exec", {"command": "echo aiops-ok"}, web_search=False)
    )
    assert "aiops-ok" in out


def test_sdk_patches_install_web_guard(monkeypatch):
    """联网搜索开关要写入 harness 环境，并挂载终端外网守卫插件。"""
    from app.core import dsh_runtime as rt

    monkeypatch.setattr(rt, "bridge_enabled", lambda ctx: False)
    monkeypatch.setattr(rt, "builtin_web_search_usable", lambda: False)

    paths, env = rt._sdk_patches(_context(web_search=False), "s1")
    assert "aiops-web-guard" in _patch_text(paths)
    assert env["AIOPS_WEB_SEARCH_OFF"] == "1"

    paths, env = rt._sdk_patches(_context(web_search=True), "s1")
    assert env["AIOPS_WEB_SEARCH_OFF"] == "0"


def test_chat_status_prefers_builtin(client, monkeypatch):
    from app.api import chat as chat_api

    monkeypatch.setattr(chat_api.dsh_runtime, "builtin_web_search_ready", lambda ctx: True)
    resp = client.get("/api/chat/web-search/status")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["enabled"] is True
    assert data["available"] is True
    assert data["plugin_enabled"] is True
    assert data["can_control"] is True
    assert data["provider"] == "builtin"
    assert "内置" in data["provider_label"]


def test_chat_toggle_syncs_web_search_plugin(client, monkeypatch):
    """对话开关应双向同步「联网搜索」插件启停。"""
    from app.api import chat as chat_api

    monkeypatch.setattr(chat_api.dsh_runtime, "builtin_web_search_ready", lambda ctx: True)
    try:
        off = client.put("/api/chat/web-search/state", json={"enabled": False})
        assert off.status_code == 200, off.text
        assert off.json()["plugin_enabled"] is False
        assert off.json()["enabled"] is False
        assert off.json()["available"] is True

        # 插件页看到的启停状态随之变化
        status = client.get("/api/chat/web-search/status").json()
        assert status["plugin_enabled"] is False
        assert status["enabled"] is False

        on = client.put("/api/chat/web-search/state", json={"enabled": True})
        assert on.status_code == 200, on.text
        assert on.json()["plugin_enabled"] is True
        assert on.json()["enabled"] is True
    finally:
        client.put("/api/chat/web-search/state", json={"enabled": True})


class _FakeResponse:
    text = (
        '<rss version="2.0"><channel>'
        "<item><title>DeepSeek 发布</title><link>https://example.com/a</link>"
        "<description>官方发布说明</description><pubDate>Mon, 23 Nov 2026 08:00:00 GMT</pubDate></item>"
        "<item><title>第二条</title><link>https://example.com/b</link>"
        "<description>描述</description><pubDate>Mon, 23 Nov 2026 09:00:00 GMT</pubDate></item>"
        "</channel></rss>"
    )


def test_bing_rss_parses_items(monkeypatch):
    from app.core import web_search as ws

    monkeypatch.setattr(ws, "_send", lambda *args, **kwargs: _FakeResponse())
    items = ws._search_bing_rss({"timeout_s": 5, "include_date": True}, "DeepSeek", 1, True)
    assert len(items) == 1
    assert items[0]["title"] == "DeepSeek 发布"
    assert items[0]["url"] == "https://example.com/a"
    assert items[0]["source"] == "bing_rss"
    assert "2026" in items[0]["published_at"]


class _EmptyResponse:
    """模拟 Bing 偶发的 200 空响应。"""

    status_code = 200
    headers = {"content-type": "text/html; charset=utf-8"}
    text = ""


class _NoSleep:
    @staticmethod
    def sleep(_seconds: float) -> None:
        return None


def test_bing_rss_retries_after_empty_response(monkeypatch):
    """Bing 偶发空响应时自动重试一次，不把瞬时故障抛成用户可见错误。"""
    from app.core.capabilities.providers import search_bing_rss as mod

    sent: list[dict] = []

    def fake_send(label, method, url, *, timeout, proxy_url="", headers=None, params=None, body=None):
        sent.append(dict(params or {}))
        return _EmptyResponse() if len(sent) == 1 else _FakeResponse()

    monkeypatch.setattr(mod, "time", _NoSleep)
    items = mod.search_bing_rss({"timeout_s": 5}, "DeepSeek", 1, True, send=fake_send)
    assert len(items) == 1
    assert len(sent) == 2
    # 重试换市场/语言参数，避免命中同一条异常缓存
    assert sent[1].get("mkt") == "zh-CN"


def test_bing_rss_reports_empty_body_after_retry(monkeypatch):
    """两次都拿不到内容时，错误信息要带状态码/内容类型/字节数，便于排障。"""
    from app.core.capabilities.providers import search_bing_rss as mod
    from app.core.capabilities.providers._support import WebSearchError

    monkeypatch.setattr(mod, "time", _NoSleep)
    with pytest.raises(WebSearchError) as exc:
        mod.search_bing_rss(
            {"timeout_s": 5}, "DeepSeek", 5, False, send=lambda *args, **kwargs: _EmptyResponse()
        )
    message = str(exc.value)
    assert "返回空内容" in message
    assert "HTTP 200" in message and "0 字节" in message


def test_web_query_strips_instruction():
    from app.core.run_manager import _web_query

    assert _web_query("联网搜索 DeepSeek V4.1 Flash 的发布时间，并给出信息来源") == (
        "DeepSeek V4.1 Flash 的发布时间"
    )
    assert _web_query("帮我搜一下 英伟达最新财报") == "英伟达最新财报"
    assert _web_query("") == ""


def test_core_web_search_has_no_provider_implementations():
    """3.4 CI 门禁：搜索实现只允许在 providers/search_*.py，核心文件不得内联实现或引擎名。"""
    from app.core import web_search as ws

    source = Path(ws.__file__).read_text(encoding="utf-8")
    assert "def _search_" not in source
    for name in (
        "duckduckgo",
        "bing_rss",
        "searxng",
        "tavily",
        "bing",
        "baidu",
        "zhipu",
        "bocha",
    ):
        assert name not in source, f"引擎名 {name} 不应出现在 web_search.py"
