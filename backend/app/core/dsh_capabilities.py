"""dsh 版本适配层。

平台的所有 dsh 依赖（CLI 定位、版本号、运行能力）都收敛到这里：
- 上层业务只调用本模块的 ``cli_argv`` / ``sdk_launch`` / ``capabilities``，
  不直接 ``shutil.which`` 或硬编码版本判断；
- 能力按「组件是否可用」真实探测（CLI / SDK / Node），升级后调用
  ``clear_cache`` 即可让新的版本立即生效；
- 后续 dsh 升级若出现命令或启动方式变化，只需改这一层。

能力清单 ``CAPABILITIES`` 是扩展点：新增 dsh 能力时在这里追加一条声明，
平台设置页会自动展示其可用状态，无需改动前端。
"""
from __future__ import annotations

import importlib.metadata
import importlib.util
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import settings

# 版本号：0.2.0-rc.2 / 0.2.1 / 1.0.0-beta.3
_VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?")
# 探测结果缓存时长：升级后由 clear_cache 主动失效，无需等 TTL
_CACHE_TTL = 300.0
# 内置联网搜索（web_search / web_fetch）按模型路由自动选择提供方的能力起点：
# 此版本起 DeepSeek 模型走服务端搜索（免费不按次收费），其他模型走 DeepSeek Search API
BUILTIN_WEB_SEARCH_MIN_VERSION = "0.2.2-rc.5"

_cache: dict[str, Any] = {
    "exe_at": 0.0,
    "cli_exe": None,
    "ver_at": 0.0,
    "cli_version": None,
    "sdk_at": 0.0,
    "sdk_version": None,
    "launch_at": 0.0,
    "launch": None,
}


def parse_version(text: str | None) -> tuple[int, int, int, int, tuple[tuple[int, Any], ...]] | None:
    """把版本串解析为可比较的元组；无法解析返回 None。

    ``0.2.0-rc.2`` → (0, 2, 0, 0, ((1, 'rc'), (0, 2)))
    ``0.2.0``      → (0, 2, 0, 1, ())
    第 4 位表示是否为正式版，保证预发布版本小于同号正式版。
    """
    match = _VERSION_RE.search(text or "")
    if not match:
        return None
    major, minor, patch = int(match.group(1)), int(match.group(2)), int(match.group(3))
    prerelease = match.group(4)
    if not prerelease:
        return (major, minor, patch, 1, ())
    parts: list[tuple[int, Any]] = []
    for token in prerelease.split("."):
        parts.append((0, int(token)) if token.isdigit() else (1, token))
    return (major, minor, patch, 0, tuple(parts))


def is_newer(latest: str | None, current: str | None) -> bool:
    """latest 是否严格新于 current；任一侧无法解析时按字符串不等判断。"""
    latest_key = parse_version(latest)
    current_key = parse_version(current)
    if latest_key and current_key:
        return latest_key > current_key
    return bool(latest) and (latest or "") != (current or "")


def clear_cache() -> None:
    """升级 / 环境变化后失效探测缓存，下一次调用重新解析路径与版本。"""
    _cache.update(
        {
            "exe_at": 0.0,
            "cli_exe": None,
            "ver_at": 0.0,
            "cli_version": None,
            "sdk_at": 0.0,
            "sdk_version": None,
            "launch_at": 0.0,
            "launch": None,
        }
    )


def _fresh(key: str) -> bool:
    """某个探测结果是否在有效期内（未命中 / 探测为 None 也会被缓存）。"""
    at = float(_cache.get(f"{key}_at") or 0.0)
    return bool(at) and time.time() - at < _CACHE_TTL


def cli_executable() -> str | None:
    """全局 dsh 可执行文件（Windows 上通常是 dsh.cmd）。"""
    if _fresh("exe"):
        return str(_cache["cli_exe"]) if _cache["cli_exe"] else None
    path = None
    for name in ("dsh.cmd", "dsh.exe", "dsh"):
        path = shutil.which(name)
        if path:
            break
    # 负结果同样缓存：PATH 里可能有慢盘/网络盘，未安装时每次探测要 0.7s+
    _cache["cli_exe"] = path
    _cache["exe_at"] = time.time()
    return path


def cli_available() -> bool:
    return cli_executable() is not None


def wrap_command(executable: str, args: list[str]) -> list[str]:
    """Windows 下 .cmd/.bat 需经 cmd.exe 执行，其余平台直接调用。"""
    if os.name == "nt" and executable.lower().endswith((".cmd", ".bat")):
        return [os.environ.get("COMSPEC", "cmd.exe"), "/c", executable, *args]
    return [executable, *args]


def cli_argv(args: list[str]) -> list[str]:
    """统一构造 dsh CLI 命令；未安装时抛出可读错误。"""
    executable = cli_executable()
    if executable is None:
        raise RuntimeError(
            "未找到 dsh CLI，请执行 npm i -g @deepseek-ai/dsh 安装后重启平台"
        )
    return wrap_command(executable, args)


def _read_cli_version() -> str | None:
    executable = cli_executable()
    if executable is None:
        return None
    try:
        result = subprocess.run(
            wrap_command(executable, ["--version"]),
            capture_output=True,
            text=True,
            timeout=20,
            # Python 版 dsh 运行时（Linux 容器内置）要求显式 DSH_HOME，否则 --version 直接退出
            env={**os.environ, "DSH_HOME": str(settings.dsh_home), "NO_COLOR": "1"},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    for line in (result.stdout or "").splitlines():
        match = _VERSION_RE.search(line)
        if match:
            return match.group(0)
    return None


def cli_version(refresh: bool = False) -> str | None:
    """dsh CLI 版本；探测失败返回 None（CLI 未安装 / 无法执行）。"""
    if not refresh and _fresh("ver"):
        return str(_cache["cli_version"]) if _cache["cli_version"] else None
    version = _read_cli_version()
    _cache["cli_version"] = version
    _cache["ver_at"] = time.time()
    return version


def sdk_version() -> str | None:
    """Python SDK 版本；未安装返回 None（仅装了模块但无元数据时返回 unknown）。"""
    if _fresh("sdk"):
        return str(_cache["sdk_version"]) if _cache["sdk_version"] else None
    version: str | None
    try:
        version = importlib.metadata.version("deepseek-harness-sdk")
    except importlib.metadata.PackageNotFoundError:
        version = "unknown" if importlib.util.find_spec("deepseek_harness") else None
    _cache["sdk_version"] = version
    _cache["sdk_at"] = time.time()
    return version


def sdk_available() -> bool:
    return importlib.util.find_spec("deepseek_harness") is not None


def cli_version_at_least(minimum: str) -> bool:
    """CLI 版本是否不低于 minimum；无法探测时按不支持处理。"""
    current_key = parse_version(cli_version())
    minimum_key = parse_version(minimum)
    return bool(current_key and minimum_key and current_key >= minimum_key)


def builtin_web_search_available() -> bool:
    """dsh 是否具备内置联网搜索（版本适配层的统一出口）。

    0.2.2-rc.5 起 dsh-web 在未固定 searchProvider 时按模型路由选择提供方：
    DeepSeek 路由走服务端 Messages 搜索，其他路由走 DeepSeek Search API。
    """
    return cli_available() and cli_version_at_least(BUILTIN_WEB_SEARCH_MIN_VERSION)


def node_executable() -> str | None:
    return shutil.which("node")


def sdk_launch() -> tuple[str, str]:
    """定位系统 node 与全局 dsh bin.js（SDK 模式驱动系统 dsh，不用 bundled runtime）。"""
    if _fresh("launch") and _cache["launch"]:
        return _cache["launch"]
    node = node_executable()
    # 显式配置优先：AIOPS_DSH_BIN 指向 dsh 的 lib/bin.js（独立安装目录、绿色部署）
    configured = (getattr(settings, "dsh_bin", "") or "").strip()
    if configured and configured.lower().endswith((".js", ".cjs")):
        configured_path = Path(configured).expanduser()
        if configured_path.is_file() and node:
            launch = (node, str(configured_path))
            _cache["launch"] = launch
            _cache["launch_at"] = time.time()
            return launch
    candidates: list[Path] = []
    for name in ("dsh.cmd", "dsh.exe", "dsh"):
        exe = shutil.which(name)
        if exe:  # dsh.cmd 位于 <npm-global>/，bin.js 在 <npm-global>/node_modules/ 下
            candidates.append(
                Path(exe).resolve().parent / "node_modules" / "@deepseek-ai" / "dsh" / "lib" / "bin.js"
            )
    # 先看 which 推出的候选，命中就不再执行 npm（Windows 下 npm 子进程要 1-3s，
    # 这段开销会直接加在首条消息的冷启动上）
    if node and any(c.is_file() for c in candidates):
        launch = (node, str(next(c for c in candidates if c.is_file())))
        _cache["launch"] = launch
        _cache["launch_at"] = time.time()
        return launch
    try:
        argv = wrap_command("npm", ["root", "-g"]) if os.name == "nt" else ["npm", "root", "-g"]
        npm_root = subprocess.run(argv, capture_output=True, text=True, timeout=15).stdout.strip()
        if npm_root:
            candidates.append(Path(npm_root) / "@deepseek-ai" / "dsh" / "lib" / "bin.js")
    except (OSError, subprocess.SubprocessError):
        pass
    if node:
        for candidate in candidates:
            if candidate.is_file():
                launch = (node, str(candidate))
                _cache["launch"] = launch
                _cache["launch_at"] = time.time()
                return launch
    raise RuntimeError(
        "SDK 模式需要系统 Node.js 与全局 @deepseek-ai/dsh CLI："
        "请执行 npm i -g @deepseek-ai/dsh 后重启平台；"
        "或设置 AIOPS_DSH_RUNTIME_MODE=local 使用内置本地运行时"
    )


@dataclass(frozen=True)
class DshCapability:
    """一条 dsh 能力声明：依赖哪些组件，供设置页展示可用状态。"""

    key: str
    title: str
    requires: tuple[str, ...]
    description: str = ""


# 扩展点：dsh 新增能力时在此追加，平台会自动探测并按依赖展示可用性
CAPABILITIES: tuple[DshCapability, ...] = (
    DshCapability("web_gui", "官方 Web GUI 托管", ("cli",), "托管 dsh web，渲染 dsh.client 客户端扩展"),
    DshCapability("plugin_market", "插件市场安装", ("cli",), "通过 dsh plugin 安装 / 卸载市场插件"),
    DshCapability("sdk_runtime", "SDK 运行时", ("cli", "sdk", "node"), "驱动 dsh CLI 子进程执行 Agent"),
    DshCapability(
        "builtin_web_search",
        "内置联网搜索",
        ("cli",),
        f"web_search / web_fetch 按模型路由自动选提供方（dsh >= {BUILTIN_WEB_SEARCH_MIN_VERSION}）",
    ),
    DshCapability("local_runtime", "本地运行时", (), "无 SDK 环境时的内置运行时兜底"),
    DshCapability("image_generation", "图像生成模型", (), "多模态图像输出（本地运行时）"),
)

_COMPONENT_TITLES = {"cli": "dsh CLI", "sdk": "Python SDK", "node": "Node.js"}


def component_states() -> dict[str, bool]:
    """各依赖组件是否可用（按真实探测，不做版本猜测）。"""
    return {
        "cli": cli_available(),
        "sdk": sdk_available(),
        "node": node_executable() is not None,
    }


def capabilities() -> dict[str, Any]:
    """当前 dsh 适配层快照：版本、组件、能力矩阵。"""
    states = component_states()
    return {
        "runtime_mode": (settings.dsh_runtime_mode or "sdk").lower(),
        "profile": settings.dsh_profile,
        "versions": {"cli": cli_version(), "sdk": sdk_version()},
        "components": {
            key: {"title": _COMPONENT_TITLES[key], "available": available}
            for key, available in states.items()
        },
        "features": [
            {
                "key": item.key,
                "title": item.title,
                "description": item.description,
                "requires": list(item.requires),
                "available": all(states.get(dep, False) for dep in item.requires),
                "missing": [dep for dep in item.requires if not states.get(dep, False)],
            }
            for item in CAPABILITIES
        ],
    }
