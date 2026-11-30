"""dsh 版本适配层 + 一键升级 / 回滚接口测试。"""
from __future__ import annotations

import json
import time

import pytest

from app.core import dsh_capabilities, dsh_compat, dsh_upgrade


def test_parse_version_ordering() -> None:
    """预发布版本应小于同号正式版，rc 序号按数字比较。"""
    assert dsh_capabilities.parse_version("0.2.0-rc.2") < dsh_capabilities.parse_version("0.2.0")
    assert dsh_capabilities.parse_version("0.2.0-rc.2") < dsh_capabilities.parse_version("0.2.0-rc.10")
    assert dsh_capabilities.parse_version("0.2.1") > dsh_capabilities.parse_version("0.2.0-rc.2")
    assert dsh_capabilities.parse_version("not-a-version") is None


def test_is_newer() -> None:
    """版本比较：相同不算更新；缺失本地版本时按有新版处理。"""
    assert dsh_capabilities.is_newer("0.2.1", "0.2.0-rc.2") is True
    assert dsh_capabilities.is_newer("0.2.0-rc.2", "0.2.0-rc.2") is False
    assert dsh_capabilities.is_newer("0.2.0", "0.2.0-rc.2") is True
    assert dsh_capabilities.is_newer("0.3.0", "") is True
    assert dsh_capabilities.is_newer("", "0.2.0") is False


def test_capabilities_shape() -> None:
    """能力矩阵应包含版本、组件与扩展点声明。"""
    caps = dsh_capabilities.capabilities()
    assert set(caps["versions"]) == {"cli", "sdk"}
    assert set(caps["components"]) == {"cli", "sdk", "node"}
    keys = {item["key"] for item in caps["features"]}
    assert {"web_gui", "plugin_market", "sdk_runtime", "local_runtime"} <= keys
    for item in caps["features"]:
        assert isinstance(item["available"], bool)
        assert isinstance(item["missing"], list)


def test_status_endpoint(client) -> None:
    """状态接口应返回 CLI/SDK 版本卡片与能力矩阵。"""
    response = client.get("/api/dsh-upgrade/status")
    assert response.status_code == 200, response.text
    data = response.json()
    assert [item["key"] for item in data["components"]] == ["cli", "sdk"]
    assert "capabilities" in data
    assert isinstance(data["log_tail"], list)
    assert data["running"] is False


@pytest.mark.asyncio
async def test_check_updates_marks_new_versions(client, monkeypatch: pytest.MonkeyPatch) -> None:
    """检查更新应把最新版本写入组件卡片并标记可升级。"""
    async def fake_latest(refresh: bool = False) -> dict:
        dsh_upgrade._latest.update(
            {"cli": "9.9.9", "sdk": "9.9.9", "at": time.time(), "errors": {}}
        )
        return dsh_upgrade._latest

    monkeypatch.setattr(dsh_upgrade, "latest_versions", fake_latest)
    response = client.post("/api/dsh-upgrade/check")
    assert response.status_code == 200, response.text
    components = {item["key"]: item for item in response.json()["components"]}
    assert components["cli"]["latest"] == "9.9.9"
    assert components["sdk"]["has_update"] is True


@pytest.mark.asyncio
async def test_start_upgrade_conflicts_when_running(client, monkeypatch: pytest.MonkeyPatch) -> None:
    """已有升级任务时应返回 409，且不会重复启动。"""
    monkeypatch.setitem(dsh_upgrade._state, "running", True)
    try:
        response = client.post("/api/dsh-upgrade/start", json={})
        assert response.status_code == 409, response.text
        assert "进行中" in response.json()["detail"]
    finally:
        monkeypatch.setitem(dsh_upgrade._state, "running", False)


def test_log_endpoint_offset(client) -> None:
    """日志接口按 offset 返回增量内容。"""
    response = client.get("/api/dsh-upgrade/log", params={"offset": 0})
    assert response.status_code == 200, response.text
    data = response.json()
    assert isinstance(data["lines"], list)
    assert data["offset"] >= 0
    assert data["running"] is False


@pytest.mark.asyncio
async def test_run_success_flow(monkeypatch: pytest.MonkeyPatch) -> None:
    """升级任务成功后应记录日志、校验版本并复位状态。"""
    executed: list[list[str]] = []

    def fake_exec(argv: list[str], timeout: float = 0) -> bool:
        executed.append(argv)
        return True

    monkeypatch.setattr(dsh_upgrade, "_exec", fake_exec)
    monkeypatch.setattr(dsh_upgrade, "_flush_log_file", lambda: None)
    dsh_upgrade._state.update({"running": True, "log": [], "ok": None})

    await dsh_upgrade._run(["sdk"], None, False)

    assert dsh_upgrade._state["ok"] is True
    assert dsh_upgrade._state["running"] is False
    assert executed and executed[0][-2:] == ["-U", "deepseek-harness-sdk"]
    assert any("升级完成" in line for line in dsh_upgrade._state["log"])


@pytest.mark.asyncio
async def test_run_failure_flow(monkeypatch: pytest.MonkeyPatch) -> None:
    """命令失败时状态为失败并保留错误信息。"""
    monkeypatch.setattr(dsh_upgrade, "_exec", lambda argv, timeout=0: False)
    monkeypatch.setattr(dsh_upgrade, "_flush_log_file", lambda: None)
    dsh_upgrade._state.update({"running": True, "log": [], "ok": None, "error": None})

    await dsh_upgrade._run(["cli"], None, False)

    assert dsh_upgrade._state["ok"] is False
    assert dsh_upgrade._state["running"] is False
    assert "升级失败" in (dsh_upgrade._state["error"] or "")


def test_install_argv_pinned_sdk() -> None:
    """回滚时 pip 命令应安装精确版本。"""
    assert dsh_upgrade._install_argv("sdk", "0.2.1rc2")[-1] == "deepseek-harness-sdk==0.2.1rc2"
    assert dsh_upgrade._install_argv("sdk")[-1] == "deepseek-harness-sdk"


@pytest.mark.asyncio
async def test_start_records_rollback_point(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """升级启动前应把当前版本写入回滚点文件。"""
    monkeypatch.setattr(dsh_upgrade.settings, "dsh_home", tmp_path)
    monkeypatch.setattr(
        dsh_upgrade,
        "_current_version",
        lambda key: {"cli": "0.2.0-rc.2", "sdk": "0.2.1rc2"}.get(key, ""),
    )
    monkeypatch.setattr(dsh_upgrade.dsh_web, "status", lambda: {"running": False, "port": None})

    async def fake_run(*args, **kwargs) -> None:
        dsh_upgrade._state["running"] = False

    monkeypatch.setattr(dsh_upgrade, "_run", fake_run)
    dsh_upgrade._state.update({"running": False, "ok": None, "log": []})

    await dsh_upgrade.start(["sdk"])
    await dsh_upgrade._task

    saved = json.loads((tmp_path / "upgrade-rollback.json").read_text(encoding="utf-8"))
    assert saved["versions"] == {"sdk": "0.2.1rc2"}
    assert saved["created_at"]


@pytest.mark.asyncio
async def test_rollback_flow(monkeypatch: pytest.MonkeyPatch) -> None:
    """回滚应按回滚点安装旧版本，成功后清除回滚点。"""
    point = {"versions": {"sdk": "0.2.1rc2"}, "created_at": time.time()}
    monkeypatch.setattr(dsh_upgrade, "_read_rollback", lambda: point)
    monkeypatch.setattr(
        dsh_upgrade, "_current_version", lambda key: "0.2.2rc2" if key == "sdk" else ""
    )
    monkeypatch.setattr(dsh_upgrade.dsh_web, "status", lambda: {"running": False, "port": None})
    executed: list[list[str]] = []
    monkeypatch.setattr(
        dsh_upgrade, "_exec", lambda argv, timeout=0: executed.append(argv) or True
    )
    monkeypatch.setattr(dsh_upgrade, "_flush_log_file", lambda: None)
    cleared: list[bool] = []
    monkeypatch.setattr(dsh_upgrade, "_clear_rollback", lambda: cleared.append(True))
    dsh_upgrade._state.update({"running": False, "ok": None, "action": "upgrade", "log": []})

    await dsh_upgrade.rollback()
    await dsh_upgrade._task

    assert dsh_upgrade._state["ok"] is True
    assert dsh_upgrade._state["action"] == "rollback"
    assert executed and executed[0][-1] == "deepseek-harness-sdk==0.2.1rc2"
    assert cleared


def test_rollback_without_point(client, monkeypatch: pytest.MonkeyPatch) -> None:
    """没有回滚点时接口返回 409。"""
    monkeypatch.setattr(
        dsh_upgrade, "_read_rollback", lambda: {"versions": {}, "created_at": None}
    )
    monkeypatch.setitem(dsh_upgrade._state, "running", False)
    response = client.post("/api/dsh-upgrade/rollback", json={})
    assert response.status_code == 409, response.text
    assert "没有可回滚" in response.json()["detail"]


def test_rollback_when_version_matches(client, monkeypatch: pytest.MonkeyPatch) -> None:
    """当前版本已等于回滚点时返回 400，避免无意义重装。"""
    monkeypatch.setattr(
        dsh_upgrade,
        "_read_rollback",
        lambda: {"versions": {"sdk": "0.2.1rc2"}, "created_at": time.time()},
    )
    monkeypatch.setattr(dsh_upgrade, "_current_version", lambda key: "0.2.1rc2")
    monkeypatch.setitem(dsh_upgrade._state, "running", False)
    response = client.post("/api/dsh-upgrade/rollback", json={})
    assert response.status_code == 400, response.text
    assert "无需回滚" in response.json()["detail"]


@pytest.mark.parametrize(
    ("version", "spec", "expected"),
    [
        ("0.2.2-rc.5", "^0.2.0", True),
        ("0.3.0", "^0.2.0", False),
        ("0.2.5", "~0.2.0", True),
        ("0.3.0", "~0.2.0", False),
        ("0.2.0-rc.2", ">=0.2.0-rc.1 <0.3.0", True),
        ("0.2.9", "0.2.x", True),
        ("0.3.0", "0.2.x", False),
        ("0.2.0", ">=1.0.0", False),
        ("0.2.5", "0.2.0 - 0.3.0", True),
        ("0.2.5", "^1.0.0 || ^0.2.0", True),
        ("0.2.5", "*", True),
        ("0.2.5", "next", None),
    ],
)
def test_satisfies_ranges(version: str, spec: str, expected: bool | None) -> None:
    """npm 风格版本范围解析。"""
    assert dsh_compat.satisfies(version, spec) is expected


def test_compat_check_plugins(monkeypatch: pytest.MonkeyPatch) -> None:
    """按插件声明的 engines.dsh / peerDependencies 判定兼容性。"""
    dsh_compat.clear_cache()
    monkeypatch.setattr(
        dsh_compat.plugin_market,
        "plugin_packages",
        lambda: [
            {
                "name": "ok-plugin",
                "profile": "web",
                "spec": "^0.2.0",
                "manifest": {"version": "1.0.0", "engines": {"dsh": "^0.2.0"}},
            },
            {
                "name": "bad-plugin",
                "profile": "web",
                "spec": "1.0.0",
                "manifest": {
                    "version": "1.0.0",
                    "peerDependencies": {"@deepseek-ai/dsh": ">=0.3.0"},
                },
            },
            {
                "name": "plain-plugin",
                "profile": "weftrix",
                "spec": "1.0.0",
                "manifest": {"version": "1.0.0"},
            },
            {"name": "missing", "profile": "web", "spec": "1.0.0", "manifest": {}},
        ],
    )
    report = dsh_compat.check("0.2.2-rc.5")
    assert report["incompatible"] == ["bad-plugin"]
    assert report["ok"] is False
    statuses = {item["name"]: item["status"] for item in report["plugins"]}
    assert statuses == {
        "ok-plugin": "compatible",
        "bad-plugin": "incompatible",
        "plain-plugin": "undeclared",
    }
    dsh_compat.clear_cache()


def test_start_blocked_by_incompatible_plugin(client, monkeypatch: pytest.MonkeyPatch) -> None:
    """存在不兼容插件且未强制时，升级接口返回 409。"""
    monkeypatch.setitem(dsh_upgrade._latest, "cli", "0.2.2-rc.5")
    monkeypatch.setattr(
        dsh_upgrade.dsh_compat,
        "check",
        lambda target: {
            "target": target,
            "ok": False,
            "plugins": [
                {"name": "bad-plugin", "status": "incompatible", "required": ">=0.3.0"}
            ],
            "incompatible": ["bad-plugin"],
        },
    )
    monkeypatch.setitem(dsh_upgrade._state, "running", False)
    response = client.post("/api/dsh-upgrade/start", json={"components": ["cli"]})
    assert response.status_code == 409, response.text
    assert "不兼容" in response.json()["detail"]


def test_start_force_allows_incompatible(client, monkeypatch: pytest.MonkeyPatch) -> None:
    """force=true 时允许跳过插件兼容性阻断。"""
    monkeypatch.setitem(dsh_upgrade._latest, "cli", "0.2.2-rc.5")
    monkeypatch.setattr(
        dsh_upgrade.dsh_compat,
        "check",
        lambda target: {
            "target": target,
            "ok": False,
            "plugins": [
                {"name": "bad-plugin", "status": "incompatible", "required": ">=0.3.0"}
            ],
            "incompatible": ["bad-plugin"],
        },
    )
    monkeypatch.setattr(dsh_upgrade, "_write_rollback", lambda versions: None)
    monkeypatch.setattr(dsh_upgrade, "_current_version", lambda key: "0.2.0-rc.2")
    monkeypatch.setattr(dsh_upgrade.dsh_web, "status", lambda: {"running": False, "port": None})

    async def fake_run(*args, **kwargs) -> None:
        dsh_upgrade._state["running"] = False

    monkeypatch.setattr(dsh_upgrade, "_run", fake_run)
    monkeypatch.setitem(dsh_upgrade._state, "running", False)
    response = client.post(
        "/api/dsh-upgrade/start", json={"components": ["cli"], "force": True}
    )
    assert response.status_code == 200, response.text
    assert response.json()["running"] is True
