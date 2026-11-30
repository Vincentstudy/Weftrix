"""DSH 插件兼容 + 官方 Web GUI 托管测试。

- 插件能力识别（组合包 / dsh.client / 版本约束）：使用临时 profile 目录验证；
- 版本豁免安装流程：mock dsh CLI 调用，验证「默认探测 → 兼容模式授予豁免 → 重试成功」；
- Web GUI 状态接口：真实 HTTP 调用，验证未启动时的返回结构与停止接口。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.config import settings
from app.core import plugin_market


def _write_profile(root: Path, package_json: dict, manifests: dict[str, dict]) -> None:
    profile = root / "profiles" / "web"
    profile.mkdir(parents=True, exist_ok=True)
    (profile / "package.json").write_text(json.dumps(package_json, ensure_ascii=False), encoding="utf-8")
    for name, manifest in manifests.items():
        target = profile / "node_modules" / name
        target.mkdir(parents=True, exist_ok=True)
        (target / "package.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")


def test_plugin_capabilities_and_bundles(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """dsh.bundle / dsh.client / engines / peer 约束应被正确识别。"""
    _write_profile(
        tmp_path,
        {
            "dependencies": {"@scope/demo": "1.0.0"},
            "dsh": {"profile": {"bundles": ["@deepseek-ai/dsh-base", "@scope/demo"]}},
        },
        {
            "@scope/demo": {
                "name": "@scope/demo",
                "version": "1.0.0",
                "engines": {"dsh": ">=0.2.2-rc.1"},
                "peerDependencies": {"@deepseek-ai/dsh": ">=0.2.2-rc.1"},
                "dsh": {
                    "bundle": {"patch": "./cordis.patch.yml"},
                    "client": {"inject": ["@scope/demo/client"], "platform": "web"},
                },
            }
        },
    )
    monkeypatch.setattr(settings, "dsh_home", tmp_path)

    capabilities = plugin_market.plugin_capabilities("@scope/demo")
    assert capabilities["is_bundle"] is True
    assert capabilities["bundle_enabled"] is True
    assert capabilities["client_ui"] is True
    assert capabilities["client_platform"] == "web"
    assert capabilities["engines_dsh"] == ">=0.2.2-rc.1"
    assert capabilities["required_dsh"] == ">=0.2.2-rc.1"
    assert plugin_market.enabled_bundles() == ["@deepseek-ai/dsh-base", "@scope/demo"]


def test_plugin_capabilities_missing_manifest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """未安装的包不应抛错，返回全 False 的能力标识。"""
    monkeypatch.setattr(settings, "dsh_home", tmp_path)
    capabilities = plugin_market.plugin_capabilities("not-installed")
    assert capabilities["is_bundle"] is False
    assert capabilities["client_ui"] is False
    assert plugin_market.enabled_bundles() == []


def test_parse_exemptions_dedup_and_wrapped_lines() -> None:
    """dsh 兼容检查输出中的 allow-version 行应被完整解析并去重。"""
    output = (
        "Plugin @scope/demo@1.2.3 is incompatible with dsh 0.2.0-rc.2.\n"
        "  dsh plugin --profile web allow-version @scope/demo@1.2.3 "
        "--dsh-version 0.2.0-rc.2 --accept-risk\n"
        "  dsh plugin --profile web allow-version @scope/demo@1.2.3 "
        "--dsh-version 0.2.0-rc.2 --accept-risk\n"
        "  dsh plugin --profile web allow-version @scope/sub@1.2.3 "
        "--dsh-version 0.2.0-rc.2 --accept-risk\n"
    )
    items = plugin_market._parse_exemptions(output)
    assert [item["package"] for item in items] == ["@scope/demo@1.2.3", "@scope/sub@1.2.3"]
    assert items[0]["runtime"] == "0.2.0-rc.2"


@pytest.mark.asyncio
async def test_install_requires_exemption_then_compat_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    """默认安装失败时返回待豁免清单；兼容模式授予豁免后重试成功。"""
    raw = (
        "Plugin @scope/demo@1.2.3 is incompatible with dsh 0.2.0-rc.2.\n"
        "dsh plugin --profile web allow-version @scope/demo@1.2.3 "
        "--dsh-version 0.2.0-rc.2 --accept-risk\n"
        "dsh plugin --profile web allow-version @scope/sub@1.2.3 "
        "--dsh-version 0.2.0-rc.2 --accept-risk\n"
    )
    state = {"add_calls": 0, "exemptions": []}

    async def fake_run_pnpm(args: list[str], package: str, action: str) -> dict:
        assert args == ["add", package]
        state["add_calls"] += 1
        # 未授予任何豁免前始终返回版本不兼容，授予后才模拟安装成功
        if not state["exemptions"]:
            return {
                "ok": False,
                "name": package,
                "installed": False,
                "output": raw[-1000:],
                "raw": raw,
                "error": raw,
                "latency_ms": 1,
            }
        return {
            "ok": True,
            "name": package,
            "version": "1.2.3",
            "installed": True,
            "output": "added",
            "raw": "added",
            "error": None,
            "latency_ms": 1,
        }

    async def fake_grant(package_version: str, runtime: str) -> dict:
        state["exemptions"].append((package_version, runtime))
        return {"ok": True, "package": package_version, "output": "allowed"}

    monkeypatch.setattr(plugin_market, "_run_pnpm", fake_run_pnpm)
    monkeypatch.setattr(plugin_market, "_grant_version_exemption", fake_grant)

    first = await plugin_market.install_market_plugin("@scope/demo")
    assert first["ok"] is False
    assert first["needs_exemption"] is True
    assert [item["package"] for item in first["exemptions"]] == [
        "@scope/demo@1.2.3",
        "@scope/sub@1.2.3",
    ]
    assert state["exemptions"] == []

    second = await plugin_market.install_market_plugin("@scope/demo", allow_incompatible=True)
    assert second["ok"] is True
    assert second["needs_exemption"] is False
    assert state["exemptions"] == [
        ("@scope/demo@1.2.3", "0.2.0-rc.2"),
        ("@scope/sub@1.2.3", "0.2.0-rc.2"),
    ]
    granted_ok = [item for item in second["exemptions_granted"] if item["ok"]]
    assert len(granted_ok) == 2


def test_dsh_web_status_endpoint(client) -> None:
    """状态接口应返回完整结构（未启动时 running=False，带组合包与默认端口）。"""
    response = client.get("/api/dsh-web/status")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["running"] is False
    assert data["url"] == ""
    assert isinstance(data["bundles"], list)
    assert isinstance(data["plugins"], dict)
    assert data["default_port"] >= 1


def test_dsh_web_stop_endpoint(client) -> None:
    """停止接口幂等：未运行时调用也返回 running=False。"""
    response = client.post("/api/dsh-web/stop")
    assert response.status_code == 200, response.text
    assert response.json()["running"] is False


def test_web_gui_pick_port_avoids_occupied() -> None:
    """端口占用时应顺延到空闲端口。"""
    import socket

    from app.core import dsh_web

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        occupied = sock.getsockname()[1]
        try:
            picked = dsh_web.pick_port(occupied)
            assert picked != occupied
            assert dsh_web._port_free(picked)
        finally:
            sock.close()


@pytest.mark.asyncio
async def test_market_change_reloads_running_web_gui(monkeypatch: pytest.MonkeyPatch) -> None:
    """市场插件变更后：GUI 未运行不重启；运行中则原端口自动重启；重启失败回传错误。"""
    from app.api import plugins as plugins_api

    monkeypatch.setattr(plugins_api.dsh_web, "status", lambda: {"running": False})
    assert await plugins_api._reload_web_gui() == {"needed": False, "restarted": False}

    calls: list[tuple[int | None, bool]] = []

    async def fake_start(port: int | None = None, *, restart: bool = False) -> dict:
        calls.append((port, restart))
        return {"running": True, "error": None}

    monkeypatch.setattr(plugins_api.dsh_web, "status", lambda: {"running": True, "port": 3900})
    monkeypatch.setattr(plugins_api.dsh_web, "start", fake_start)
    assert await plugins_api._reload_web_gui() == {"needed": True, "restarted": True}
    assert calls == [(3900, True)]

    async def failing_start(port: int | None = None, *, restart: bool = False) -> dict:
        return {"running": False, "error": "端口被占用"}

    monkeypatch.setattr(plugins_api.dsh_web, "start", failing_start)
    result = await plugins_api._reload_web_gui()
    assert result["needed"] is True
    assert result["restarted"] is False
    assert result["error"] == "端口被占用"
