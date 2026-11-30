"""插件安装/自研/自测/Preset 生效范围测试。"""
from __future__ import annotations

import json

from conftest import BASE_URL


def _prompt_plugin(key: str, **overrides) -> dict:
    payload = {
        "key": key,
        "name": f"自研插件 {key}",
        "version": "1.0.0",
        "author": "tester",
        "description": "测试用插件",
        "kind": "prompt",
        "system_prompt": "每次回答末尾输出：[插件生效] " + key,
        "tools": [],
        "source": "local",
        "enabled": True,
    }
    payload.update(overrides)
    return payload


def _tool_plugin(key: str) -> dict:
    return {
        "key": key,
        "name": "健康检查插件",
        "version": "1.0.0",
        "author": "tester",
        "description": "声明式 HTTP 工具插件",
        "kind": "tool",
        "system_prompt": "查询健康状态时调用 platform_health。",
        "source": "upload",
        "enabled": True,
        "tools": [
            {
                "name": "platform_health",
                "description": "读取平台健康状态",
                "parameters": {"type": "object", "properties": {}, "required": []},
                "request": {"method": "GET", "url": f"{BASE_URL}/api/health", "timeout": 10},
            }
        ],
    }


def test_samples_available(client):
    resp = client.get("/api/plugins/samples")
    assert resp.status_code == 200
    samples = resp.json()
    assert len(samples) >= 2
    assert {s["kind"] for s in samples} == {"prompt", "tool"}


def test_create_self_developed_plugin(client):
    resp = client.post("/api/plugins", json=_prompt_plugin("selfdev-a"))
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["source"] == "local" and data["kind"] == "prompt"

    listed = client.get("/api/plugins").json()
    assert any(p["key"] == "selfdev-a" for p in listed)

    # 标识重复必须拒绝
    dup = client.post("/api/plugins", json=_prompt_plugin("selfdev-a"))
    assert dup.status_code == 409


def test_install_third_party_from_zip(client):
    manifest = _tool_plugin("thirdparty-zip")
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("plugin.json", json.dumps(manifest, ensure_ascii=False))
    buf.seek(0)

    resp = client.post(
        "/api/plugins/install",
        files={"file": ("demo-plugin.zip", buf.getvalue(), "application/zip")},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["key"] == "thirdparty-zip"
    assert data["source"] == "upload"
    assert data["tools"][0]["name"] == "platform_health"


def test_install_rejects_bad_manifest(client):
    resp = client.post(
        "/api/plugins/install",
        files={"file": ("bad.json", b"{not-json", "application/json")},
    )
    assert resp.status_code == 400
    assert "JSON" in resp.json()["detail"]


def test_toggle_and_delete(client):
    created = client.post("/api/plugins", json=_prompt_plugin("toggle-me")).json()
    toggled = client.post(f"/api/plugins/{created['id']}/toggle")
    assert toggled.status_code == 200
    assert toggled.json()["enabled"] is False

    assert client.delete(f"/api/plugins/{created['id']}").status_code == 204
    assert client.get("/api/plugins").json()
    keys = {p["key"] for p in client.get("/api/plugins").json()}
    assert "toggle-me" not in keys


def test_plugin_self_test_prompt_preview(client):
    created = client.post("/api/plugins", json=_prompt_plugin("preview-me")).json()
    resp = client.post(f"/api/plugins/{created['id']}/test", json={})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert "preview-me" in data["prompt_preview"]


def test_plugin_tool_real_http_call(client):
    created = client.post("/api/plugins", json=_tool_plugin("tool-run")).json()
    resp = client.post(
        f"/api/plugins/{created['id']}/test",
        json={"tool": "platform_health", "arguments": {}},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is True, data
    assert '"ok"' in data["result"] or "ok" in data["result"]
    assert data["latency_ms"] >= 0


def test_uninstall_market_plugin(client, monkeypatch):
    """市场插件卸载：已安装时调用 dsh CLI 并返回成功；未安装返回 400。"""
    from app.core import plugin_market

    installed = {"demo-pkg": "^1.0.0"}
    removed: list[str] = []

    def fake_installed() -> dict[str, str]:
        return dict(installed)

    async def fake_run(args: list[str], package: str, action: str) -> dict:
        removed.append(package)
        installed.pop(package, None)
        return {
            "ok": True,
            "name": package,
            "version": "",
            "installed": False,
            "output": f"pnpm {args[0]} {package}",
            "error": None,
            "latency_ms": 12,
        }

    monkeypatch.setattr(plugin_market, "installed_plugins", fake_installed)
    monkeypatch.setattr(plugin_market, "_run_pnpm", fake_run)

    resp = client.post("/api/plugins/market/uninstall", json={"name": "demo-pkg"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is True and data["installed"] is False
    assert removed == ["demo-pkg"]

    # 已不在 profile 依赖中：直接拒绝
    again = client.post("/api/plugins/market/uninstall", json={"name": "demo-pkg"})
    assert again.status_code == 400
    assert "未安装" in again.json()["detail"]

    # 非法包名（含路径穿越）被 core 校验拦截
    bad = client.post("/api/plugins/market/uninstall", json={"name": "../../etc/passwd"})
    assert bad.status_code == 400
    assert "不合法" in bad.json()["detail"]


def test_market_pagination(client, monkeypatch):
    """插件市场分页：按 page/page_size 切片，返回总数与仓库地址。"""
    import time

    from app.core import plugin_market

    items = [
        {
            "name": f"demo-plugin-{i}",
            "title": f"owner/demo-plugin-{i}",
            "description": "测试插件",
            "homepage": f"https://awesome-dsh-plugin.com/p/owner/demo-plugin-{i}/",
            "repository": f"https://github.com/owner/demo-plugin-{i}",
            "category": "tools",
            "category_title": "工具与能力",
            "version": "1.0.0",
            "published_at": "2026-11-08T00:00:00+00:00",
            "published_ts": 10_000 - i,
            "keywords": [],
        }
        for i in range(25)
    ]
    monkeypatch.setitem(plugin_market._cache, "items", items)
    monkeypatch.setitem(plugin_market._cache, "categories", [{"key": "tools", "title": "工具与能力"}])
    monkeypatch.setitem(plugin_market._cache, "fetched_at", time.time())
    monkeypatch.setattr(plugin_market, "installed_plugins", lambda: {"demo-plugin-3": "^1.0.0"})

    resp = client.get("/api/plugins/market", params={"page": 2, "page_size": 10})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["total"] == 25
    assert data["page"] == 2 and data["page_size"] == 10
    assert data["total_pages"] == 3
    assert [i["name"] for i in data["items"]] == [f"demo-plugin-{i}" for i in range(10, 20)]
    assert all(i["installed"] is False for i in data["items"])

    first = client.get("/api/plugins/market", params={"page": 1, "page_size": 10}).json()
    assert first["items"][3]["installed"] is True
    assert first["items"][3]["repository"] == "https://github.com/owner/demo-plugin-3"

    # 超出范围的页码：空列表但总数不变
    empty = client.get("/api/plugins/market", params={"page": 9, "page_size": 10}).json()
    assert empty["items"] == [] and empty["total"] == 25

    # 分类过滤后再分页
    filtered = client.get(
        "/api/plugins/market", params={"page": 1, "page_size": 10, "category": "missing"}
    ).json()
    assert filtered["total"] == 0 and filtered["total_pages"] == 1


def test_market_falls_back_to_mirror(monkeypatch):
    """首选 CDN 连接失败时自动切换镜像，不让整个插件市场报错。"""
    import asyncio

    from app.core import plugin_market

    calls: list[str] = []

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "plugins": [{"name": "demo-pkg", "title": "demo-pkg", "versions": []}],
                "metadata": {"categories": {}},
            }

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url: str):
            calls.append(url)
            if url == plugin_market.MARKET_INDEX_URLS[0]:
                raise OSError("connection reset")
            return FakeResponse()

    old_cache = dict(plugin_market._cache)
    plugin_market._cache.update({"items": [], "categories": [], "fetched_at": 0.0, "source": ""})
    monkeypatch.setattr(plugin_market.httpx, "AsyncClient", lambda **kwargs: FakeClient())
    monkeypatch.setattr(plugin_market, "installed_plugins", lambda: {})
    try:
        data = asyncio.run(plugin_market.fetch_market())
    finally:
        plugin_market._cache.clear()
        plugin_market._cache.update(old_cache)

    assert calls == list(plugin_market.MARKET_INDEX_URLS[:2])
    assert data["total"] == 1
    assert data["source"] == plugin_market.MARKET_INDEX_URLS[1]


def test_installed_market_uses_package_manifest_fallback(client, monkeypatch):
    """本地 link: 安装的插件按包内 package.json 兜底标题/版本/描述，不把 spec 当版本。"""
    from app.core import plugin_market

    async def fake_fetch(**kwargs):
        return {"total": 0, "items": []}

    monkeypatch.setitem(plugin_market._cache, "items", [])
    monkeypatch.setitem(plugin_market._cache, "categories", [])
    monkeypatch.setattr(plugin_market, "fetch_market", fake_fetch)
    monkeypatch.setattr(
        plugin_market,
        "installed_plugins",
        lambda: {"dsh-mira-projects": "link:e:/tools/plugin-src/dsh-mira-projects"},
    )
    monkeypatch.setattr(
        plugin_market,
        "_profile_manifest",
        lambda profile, name: {
            "name": name,
            "version": "0.1.0",
            "description": "DSH-projects 上下文层",
        },
    )
    monkeypatch.setattr(
        plugin_market,
        "_scan_package_signals",
        lambda name: {"tools": False, "agents": False, "prompt": False},
    )

    resp = client.get("/api/plugins/market/installed")
    assert resp.status_code == 200, resp.text
    item = next(i for i in resp.json()["items"] if i["name"] == "dsh-mira-projects")
    assert item["title"] == "dsh-mira-projects"
    assert item["version"] == "0.1.0"
    assert item["description"] == "DSH-projects 上下文层"
    assert item["installed_version"].startswith("link:")
    assert item["installed_spec"].endswith("dsh-mira-projects")
    assert item["local_source"] is True


def test_sync_install_target_uses_local_path():
    """本地源码安装的插件同步到平台 profile 时按本地路径安装，避免去 npm 找包。"""
    from app.core.plugin_market import _sync_install_target

    assert _sync_install_target("dsh-mira-projects", "link:e:/tools/plugin-src/dsh-mira-projects") == (
        "e:/tools/plugin-src/dsh-mira-projects"
    )
    assert _sync_install_target("pkg-a", "file:../pkg-a") == "../pkg-a"
    assert _sync_install_target("pkg-b", "vlink:/tmp/pkg-b") == "/tmp/pkg-b"
    # npm 包与版本范围仍按包名安装
    assert _sync_install_target("pkg-c", "^1.2.0") == "pkg-c"
    assert _sync_install_target("pkg-d", "") == "pkg-d"


def test_sync_platform_installs_local_plugin_from_path(monkeypatch):
    """平台同步对本地源码安装的插件用本地路径安装，而不是去 npm 拉包名。"""
    import asyncio

    from app.core import plugin_market

    calls: list[list[str]] = []

    async def fake_run(args, package, action, *, profile=None):
        calls.append(args)
        return {"ok": True, "name": package, "profile": profile, "installed": True}

    monkeypatch.setattr(plugin_market, "ensure_platform_profile", lambda: None)
    monkeypatch.setattr(
        plugin_market,
        "installed_plugins",
        lambda: {"dsh-mira-projects": "link:e:/src/dsh-mira-projects"},
    )
    monkeypatch.setattr(plugin_market, "platform_plugins", lambda: {})
    monkeypatch.setattr(
        plugin_market,
        "_scan_package_signals",
        lambda name: {"tools": True, "agents": False, "prompt": False},
    )
    monkeypatch.setattr(plugin_market, "_run_pnpm", fake_run)

    result = asyncio.run(plugin_market.sync_platform_profile())
    assert calls == [["add", "e:/src/dsh-mira-projects"]]
    assert result["ok"] is True
    assert result["added"] == ["dsh-mira-projects"]


def test_preset_filters_plugins(client):
    """Per-Preset 生效：Preset.plugin_ids 为 [] 时不注入任何插件。"""
    from app.core.plugins import allowed_plugins, build_prompt_fragment, build_tool_specs
    from app.database import SessionLocal
    from app.models import Plugin, Preset

    p1 = client.post("/api/plugins", json=_prompt_plugin("preset-p1")).json()
    p2 = client.post("/api/plugins", json=_tool_plugin("preset-p2")).json()

    # Preset A：只启用 p1
    resp = client.post(
        "/api/presets",
        json={
            "name": "插件测试 A",
            "description": "",
            "system_prompt": "测试",
            "mode": "standard",
            "mcp_server_ids": [],
            "plugin_ids": [p1["id"]],
        },
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["plugin_ids"] == [p1["id"]]

    # Preset B：明确不启用插件
    resp_b = client.post(
        "/api/presets",
        json={
            "name": "插件测试 B",
            "description": "",
            "system_prompt": "测试",
            "mode": "standard",
            "mcp_server_ids": [],
            "plugin_ids": [],
        },
    )
    assert resp_b.status_code == 201, resp_b.text

    with SessionLocal() as db:
        preset_a = db.get(Preset, resp.json()["id"])
        preset_b = db.get(Preset, resp_b.json()["id"])

        plugins_a = {p.key for p in allowed_plugins(db, preset_a)}
        assert "preset-p1" in plugins_a and "preset-p2" not in plugins_a

        prompt = build_prompt_fragment(allowed_plugins(db, preset_a))
        assert "preset-p1" in prompt

        assert allowed_plugins(db, preset_b) == []

        # p2 是工具型：工具名带 plugin__ 命名空间
        db_plugin = db.query(Plugin).filter(Plugin.key == "preset-p2").first()
        names = [s["function"]["name"] for s in build_tool_specs([db_plugin])]
        assert names == ["plugin__preset-p2__platform_health"]

