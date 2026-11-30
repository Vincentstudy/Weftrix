"""dsh 一键升级。

- 检查：从 npm / PyPI 镜像读取 dsh CLI 与 Python SDK 的最新版本，与本地比对；
- 升级：升级前记录当前版本作为回滚点，再执行 npm / pip 升级命令；
- 回滚：按回滚点安装升级前的精确版本（npm @x.y.z / pip ==x.y.z）；
- 执行过程输出实时写入内存日志，前端轮询
  ``/api/dsh-upgrade/log?offset=`` 即可看到进度；
- 成功后失效适配层缓存；CLI 变更前若官方 Web GUI 在运行会先停止，完成再拉起。
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from ..config import settings
from . import dsh_capabilities, dsh_compat, dsh_web

_NPM_SOURCES = (
    "https://registry.npmmirror.com/@deepseek-ai/dsh/latest",
    "https://registry.npmjs.org/@deepseek-ai/dsh/latest",
)
# 返回结构统一的 JSON API；清华镜像作为 PyPI 官方不可达时的兜底
_PYPI_SOURCES = (
    "https://pypi.org/pypi/deepseek-harness-sdk/json",
    "https://pypi.tuna.tsinghua.edu.cn/pypi/deepseek-harness-sdk/json",
)
_LATEST_TTL = 600.0
_COMMAND_TIMEOUT = 900.0
_MAX_LOG_LINES = 3000

_COMPONENTS: dict[str, dict[str, str]] = {
    "cli": {
        "title": "dsh CLI",
        "command": "npm i -g @deepseek-ai/dsh@latest",
    },
    "sdk": {
        "title": "Python SDK",
        "command": "python -m pip install -U deepseek-harness-sdk",
    },
}

_latest: dict[str, Any] = {"cli": "", "sdk": "", "at": 0.0, "errors": {}}
_state: dict[str, Any] = {
    "running": False,
    "ok": None,
    "action": "upgrade",  # upgrade | rollback（前端据此展示完成提示）
    "stage": "",
    "error": None,
    "started_at": None,
    "finished_at": None,
    "restarted_web": False,
    "log": [],
}
_lock = threading.Lock()
_task: asyncio.Task | None = None


def _log(line: str) -> None:
    """追加一行实时日志（带时间戳，超长时裁剪最旧部分）。"""
    stamp = datetime.now().strftime("%H:%M:%S")
    entry = f"[{stamp}] {line}"
    with _lock:
        lines: list[str] = _state["log"]
        lines.append(entry)
        if len(lines) > _MAX_LOG_LINES:
            del lines[: len(lines) - _MAX_LOG_LINES]


def _log_path() -> Path:
    return settings.data_dir / "logs" / "dsh-upgrade.log"


def _flush_log_file() -> None:
    """把本次升级的完整日志落盘，便于升级失败后离线排查。"""
    path = _log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(
                f"\n===== {datetime.now().isoformat(timespec='seconds')} dsh upgrade =====\n"
            )
            handle.write("\n".join(_state["log"]))
            handle.write("\n")
    except OSError:
        pass


def _rollback_path() -> Path:
    """回滚点文件：记录最近一次升级前的精确版本，供一键回滚使用。"""
    return settings.dsh_home / "upgrade-rollback.json"


def _read_rollback() -> dict[str, Any]:
    """读取回滚点；文件缺失或损坏时返回空结构。"""
    try:
        data = json.loads(_rollback_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"versions": {}, "created_at": None}
    versions = data.get("versions") if isinstance(data, dict) else None
    cleaned = {
        key: str(value)
        for key, value in (versions or {}).items()
        if key in _COMPONENTS and isinstance(value, str) and value
    }
    created_at = data.get("created_at") if isinstance(data, dict) else None
    return {
        "versions": cleaned,
        "created_at": float(created_at) if isinstance(created_at, (int, float)) else None,
    }


def _write_rollback(versions: dict[str, str]) -> None:
    """原子写入回滚点；没有有效版本时删除旧文件。"""
    path = _rollback_path()
    if not versions:
        _clear_rollback()
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        tmp.write_text(
            json.dumps({"versions": versions, "created_at": time.time()}, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp.replace(path)
    except OSError as exc:
        _log(f"保存回滚点失败：{exc}")


def _clear_rollback() -> None:
    try:
        _rollback_path().unlink()
    except OSError:
        pass


def _current_version(key: str) -> str:
    return (dsh_capabilities.cli_version() if key == "cli" else dsh_capabilities.sdk_version()) or ""


async def latest_versions(refresh: bool = False) -> dict[str, Any]:
    """读取最新版本（带缓存）：npm 查 CLI，PyPI 查 SDK，任一失败不影响另一个。"""
    if not refresh and _latest["at"] and time.time() - float(_latest["at"]) < _LATEST_TTL:
        return _latest

    errors: dict[str, str] = {}

    async def fetch_npm(client: httpx.AsyncClient) -> str:
        for url in _NPM_SOURCES:
            try:
                response = await client.get(url)
                response.raise_for_status()
                return str(response.json().get("version") or "")
            except Exception as exc:  # noqa: BLE001 - 逐个镜像降级
                errors["cli"] = str(exc) or type(exc).__name__
        return ""

    async def fetch_pypi(client: httpx.AsyncClient) -> str:
        for url in _PYPI_SOURCES:
            try:
                response = await client.get(url)
                response.raise_for_status()
                return str((response.json().get("info") or {}).get("version") or "")
            except Exception as exc:  # noqa: BLE001 - 逐个镜像降级
                errors["sdk"] = str(exc) or type(exc).__name__
        return ""

    async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
        cli, sdk = await asyncio.gather(fetch_npm(client), fetch_pypi(client))

    _latest.update({"cli": cli, "sdk": sdk, "at": time.time(), "errors": errors})
    return _latest


def snapshot() -> dict[str, Any]:
    """升级面板快照：版本对比 + 适配层能力矩阵 + 任务状态。"""
    capabilities = dsh_capabilities.capabilities()
    versions = capabilities["versions"]
    components: list[dict[str, Any]] = []
    for key, meta in _COMPONENTS.items():
        current = versions.get(key) or ""
        latest = _latest.get(key) or ""
        components.append(
            {
                "key": key,
                "title": meta["title"],
                "current": current,
                "latest": latest,
                "has_update": dsh_capabilities.is_newer(latest, current),
                "command": meta["command"],
                "error": (_latest.get("errors") or {}).get(key),
            }
        )
    with _lock:
        lines: list[str] = list(_state["log"])
    point = _read_rollback()
    rollback_components = [
        {
            "key": key,
            "title": _COMPONENTS[key]["title"],
            "current": versions.get(key) or "",
            "target": target,
        }
        for key, target in point["versions"].items()
    ]
    compatibility = dsh_compat.check(_latest.get("cli") or "")
    rollback_target = point["versions"].get("cli") or ""
    return {
        "components": components,
        "capabilities": capabilities,
        "compatibility": compatibility,
        "rollback_compatibility": dsh_compat.check(rollback_target) if rollback_target else None,
        "rollback": {
            "available": bool(rollback_components),
            "created_at": point["created_at"],
            "components": rollback_components,
        },
        "checked_at": _latest["at"],
        "running": _state["running"],
        "ok": _state["ok"],
        "action": _state["action"],
        "stage": _state["stage"],
        "error": _state["error"],
        "started_at": _state["started_at"],
        "finished_at": _state["finished_at"],
        "restarted_web": _state["restarted_web"],
        "log_count": len(lines),
        "log_tail": lines[-12:],
    }


def log_since(offset: int) -> dict[str, Any]:
    """增量日志：offset 为已读行数，返回新增行与最新 offset。"""
    with _lock:
        lines: list[str] = list(_state["log"])
    start = max(0, min(int(offset or 0), len(lines)))
    return {
        "lines": lines[start:],
        "offset": len(lines),
        "running": _state["running"],
    }


def _install_argv(key: str, version: str | None = None) -> list[str]:
    """构造安装命令；version 为空表示升级到 latest，否则安装精确版本（回滚）。"""
    if key == "cli":
        executable = shutil.which("npm")
        if executable is None:
            raise RuntimeError("未找到 npm，请先安装 Node.js / npm")
        spec = f"@deepseek-ai/dsh@{version or 'latest'}"
        return dsh_capabilities.wrap_command(executable, ["install", "-g", spec])
    spec = f"deepseek-harness-sdk=={version}" if version else "deepseek-harness-sdk"
    return [sys.executable, "-m", "pip", "install", "-U", spec]


def _exec(argv: list[str], timeout: float = _COMMAND_TIMEOUT) -> bool:
    """同步执行一条升级命令，逐行写实时日志；超时返回 False。"""
    _log("$ " + " ".join(argv))
    env = {**os.environ, "NO_COLOR": "1", "CI": "1"}
    try:
        process = subprocess.Popen(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
    except OSError as exc:
        _log(f"启动命令失败：{exc}")
        return False

    def pump() -> None:
        assert process.stdout is not None
        for line in process.stdout:
            _log(line.rstrip())

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    try:
        code = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        _log(f"命令超时（{int(timeout)}s），已终止")
        return False
    reader.join(timeout=5)
    if code != 0:
        _log(f"命令退出码 {code}")
    return code == 0


async def _run(
    keys: list[str],
    web_port: int | None,
    web_was_running: bool,
    *,
    versions: dict[str, str] | None = None,
    action: str = "upgrade",
) -> None:
    verb = "回滚" if action == "rollback" else "升级"
    try:
        if web_was_running and "cli" in keys:
            _state["stage"] = "停止 DSH Web GUI"
            _log("检测到 DSH Web GUI 正在运行，先停止以释放全局包文件…")
            await dsh_web.stop()

        for key in keys:
            target = (versions or {}).get(key)
            _state["stage"] = f"{verb} {_COMPONENTS[key]['title']}"
            detail = f" 到 {target}" if target else ""
            _log(f"开始{verb} {_COMPONENTS[key]['title']}{detail}…")
            argv = _install_argv(key, target)
            ok = await asyncio.to_thread(_exec, argv)
            if not ok:
                raise RuntimeError(f"{_COMPONENTS[key]['title']} {verb}失败，请查看日志")

        dsh_capabilities.clear_cache()
        dsh_compat.clear_cache()
        _state["stage"] = "校验版本"
        _log(
            f"{verb}命令执行完成：CLI "
            f"{dsh_capabilities.cli_version(refresh=True) or '未知'}，SDK "
            f"{dsh_capabilities.sdk_version() or '未知'}"
        )

        if web_was_running and "cli" in keys:
            _state["stage"] = "重启 DSH Web GUI"
            _log("重新启动 DSH Web GUI…")
            result = await dsh_web.start(web_port, restart=True)
            _state["restarted_web"] = bool(result.get("running"))
            if not result.get("running"):
                _log(f"DSH Web GUI 重启失败：{result.get('error') or '未知原因'}")

        if action == "rollback":
            _clear_rollback()
            _log("回滚完成，已清除回滚点。")
        _state["ok"] = True
        _state["stage"] = "完成"
        _log(f"dsh {verb}完成。Python SDK 变更需重启后端进程后生效。")
    except Exception as exc:  # noqa: BLE001 - 失败信息要完整回传给前端
        _state["ok"] = False
        _state["stage"] = "失败"
        _state["error"] = str(exc)
        _log(f"{verb}失败：{exc}")
    finally:
        _state["running"] = False
        _state["finished_at"] = time.time()
        _flush_log_file()


def _begin(action: str, keys: list[str], web_status: dict[str, Any]) -> None:
    """重置任务状态并启动后台执行；升级 / 回滚共用。"""
    global _task
    with _lock:
        _state.update(
            {
                "running": True,
                "ok": None,
                "action": action,
                "stage": "准备中",
                "error": None,
                "started_at": time.time(),
                "finished_at": None,
                "restarted_web": False,
                "log": [],
            }
        )
    _task = asyncio.create_task(
        _run(
            keys,
            web_status.get("port"),
            bool(web_status.get("running")),
            versions=_read_rollback()["versions"] if action == "rollback" else None,
            action=action,
        )
    )


def _compat_guard(target: str, *, force: bool, action: str) -> dict[str, Any]:
    """CLI 目标版本的插件兼容性校验；不兼容且未强制时抛错。"""
    if not target:
        return {"target": "", "ok": True, "plugins": [], "incompatible": []}
    report = dsh_compat.check(target)
    if report["incompatible"] and not force:
        detail = "、".join(
            f"{item['name']}（要求 {item['required'] or '未声明'}）"
            for item in report["plugins"]
            if item["status"] == "incompatible"
        )
        raise RuntimeError(
            f"目标 dsh CLI {target} 与以下插件不兼容：{detail}；"
            f"请先升级或卸载这些插件，确认风险后可强制{action}"
        )
    return report


async def start(components: list[str] | None = None, force: bool = False) -> dict[str, Any]:
    """启动一键升级（后台任务）；已有任务在跑时抛 RuntimeError。

    CLI 升级前会校验已安装插件的 dsh 版本约束，存在不兼容插件时需 force=True。
    """
    if _state["running"]:
        raise RuntimeError("已有升级任务进行中，请等待完成")
    keys = [key for key in _COMPONENTS if key in set(components or list(_COMPONENTS))]
    if not keys:
        raise ValueError("未指定有效的升级组件")

    compat: dict[str, Any] | None = None
    if "cli" in keys:
        target = _latest.get("cli") or ""
        if not target:
            await latest_versions()
            target = _latest.get("cli") or ""
        compat = _compat_guard(target, force=force, action="升级")

    # 升级前记录当前版本作为回滚点（只记录有效版本）
    previous = {key: _current_version(key) for key in keys if _current_version(key)}
    if previous:
        _write_rollback(previous)

    web_status = dsh_web.status()
    _begin("upgrade", keys, web_status)
    _log("目标组件：" + "、".join(_COMPONENTS[key]["title"] for key in keys))
    if previous:
        _log(
            "已记录回滚点："
            + "、".join(f"{_COMPONENTS[key]['title']} {version}" for key, version in previous.items())
        )
    if compat and compat.get("incompatible"):
        _log("插件兼容性：已忽略风险强制升级，涉及 " + "、".join(compat["incompatible"]))
    elif compat and compat.get("target"):
        _log(f"插件兼容性：{len(compat['plugins'])} 个已安装插件与 {compat['target']} 校验通过")
    return snapshot()


async def rollback(components: list[str] | None = None, force: bool = False) -> dict[str, Any]:
    """按最近一次升级前记录的回滚点安装精确旧版本。

    回滚 CLI 时同样校验插件兼容性，旧版本可能低于插件要求的 dsh 版本。
    """
    if _state["running"]:
        raise RuntimeError("已有升级任务进行中，请等待完成")
    point = _read_rollback()["versions"]
    if not point:
        raise RuntimeError("没有可回滚的升级记录：请先执行一次升级")
    keys = [key for key in _COMPONENTS if key in set(components or point) and point.get(key)]
    if not keys:
        raise ValueError("未指定有效的回滚组件")
    pending = [key for key in keys if _current_version(key) != point[key]]
    if not pending:
        raise ValueError("当前版本与回滚点一致，无需回滚")

    compat: dict[str, Any] | None = None
    if "cli" in pending:
        compat = _compat_guard(point["cli"], force=force, action="回滚")

    web_status = dsh_web.status()
    _begin("rollback", pending, web_status)
    _log("回滚目标：" + "、".join(f"{_COMPONENTS[key]['title']} {point[key]}" for key in pending))
    if compat and compat.get("incompatible"):
        _log("插件兼容性：已忽略风险强制回滚，涉及 " + "、".join(compat["incompatible"]))
    return snapshot()
