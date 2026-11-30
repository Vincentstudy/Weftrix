"""代码块执行：在会话工作区运行聊天里的代码片段。

仅「编程模式」会话可用（接口层校验），用于让用户在对话里一键验证
模型给出的代码。安全边界：
- 只在会话工作区目录内执行，脚本文件写入工作区下的临时目录并在结束后删除；
- 语言白名单 + 解释器存在性检查，不拼接任意 Shell 命令；
- 执行时长、代码长度、输出长度均有上限。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

_MAX_CODE_CHARS = 20000
_MAX_OUTPUT_CHARS = 12000
_DEFAULT_TIMEOUT = 15
_MAX_TIMEOUT = 60

# 语言别名 → 内部类型
_LANG_ALIASES: dict[str, str] = {
    "python": "python",
    "python3": "python",
    "py": "python",
    "javascript": "javascript",
    "js": "javascript",
    "node": "javascript",
    "mjs": "javascript",
    "bash": "bash",
    "sh": "bash",
    "shell": "bash",
    "zsh": "bash",
    "powershell": "powershell",
    "pwsh": "powershell",
    "ps1": "powershell",
    "cmd": "cmd",
    "bat": "cmd",
    "batch": "cmd",
}

_SUFFIXES = {
    "python": ".py",
    "javascript": ".js",
    "bash": ".sh",
    "powershell": ".ps1",
    "cmd": ".bat",
}

_LABELS = {
    "python": "Python",
    "javascript": "JavaScript",
    "bash": "Bash",
    "powershell": "PowerShell",
    "cmd": "CMD",
}

SUPPORTED_LANGUAGES = tuple(sorted(_LANG_ALIASES))


def normalize_language(language: str) -> str:
    """把代码块语言标记规范化为内部类型；不支持时抛 ValueError。"""
    key = (language or "").strip().lower().lstrip(".")
    kind = _LANG_ALIASES.get(key)
    if kind is None:
        raise ValueError(
            f"暂不支持运行「{language or '未标注语言'}」的代码，"
            "当前支持 Python / JavaScript / Bash / PowerShell / CMD。"
        )
    return kind


def _which(*names: str) -> str | None:
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return None


def _build_command(kind: str, script: Path) -> list[str]:
    """按语言构造解释器命令；找不到解释器时抛 ValueError（附安装提示）。"""
    if kind == "python":
        exe = sys.executable or _which("python", "python3")
        if not exe:
            raise ValueError("未找到 Python 解释器，请先在运行机器上安装 Python。")
        return [exe, "-u", str(script)]
    if kind == "javascript":
        exe = _which("node", "node.exe")
        if not exe:
            raise ValueError("未找到 Node.js，请先安装 Node.js 后再运行 JavaScript 代码。")
        return [exe, str(script)]
    if kind == "bash":
        exe = _which("bash", "bash.exe", "sh")
        if not exe:
            raise ValueError("未找到 bash，请先安装 Git Bash / WSL 后再运行 Bash 代码。")
        return [exe, str(script)]
    if kind == "powershell":
        exe = _which("pwsh", "pwsh.exe", "powershell", "powershell.exe")
        if not exe:
            raise ValueError("未找到 PowerShell，请先安装 PowerShell 7 后再运行。")
        return [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    if kind == "cmd":
        exe = _which("cmd.exe") or (os.environ.get("COMSPEC") if os.name == "nt" else None)
        if not exe:
            raise ValueError("CMD 仅在 Windows 运行机器上可用。")
        return [exe, "/d", "/c", str(script)]
    raise ValueError(f"未知的代码语言：{kind}")


def _clip(text: str) -> tuple[str, bool]:
    if len(text) > _MAX_OUTPUT_CHARS:
        return (
            text[:_MAX_OUTPUT_CHARS] + f"\n…（输出过长已截断，原文 {len(text)} 字符）",
            True,
        )
    return text, False


def run_snippet(
    code: str, language: str, cwd: Path, timeout: int | None = None
) -> dict[str, Any]:
    """在 cwd 下运行一段代码，返回退出码 / 输出 / 耗时。

    注意：该函数会真正执行用户提供的代码，调用方必须完成鉴权与模式校验。
    """
    source = (code or "").strip("\n")
    if not source.strip():
        raise ValueError("代码内容为空，无法运行。")
    if len(source) > _MAX_CODE_CHARS:
        raise ValueError(f"代码过长（{len(source)} 字符），最多支持 {_MAX_CODE_CHARS} 字符。")

    kind = normalize_language(language)
    try:
        ttl = int(timeout) if timeout is not None else _DEFAULT_TIMEOUT
    except (TypeError, ValueError):
        ttl = _DEFAULT_TIMEOUT
    ttl = min(max(ttl, 3), _MAX_TIMEOUT)

    cwd = Path(cwd).resolve()
    cwd.mkdir(parents=True, exist_ok=True)
    run_dir = cwd / ".aiops-code-run"
    run_dir.mkdir(parents=True, exist_ok=True)
    script = run_dir / f"snippet-{uuid.uuid4().hex[:10]}{_SUFFIXES[kind]}"
    script.write_text(source + "\n", encoding="utf-8")

    command = _build_command(kind, script)
    env = os.environ.copy()
    # 强制 UTF-8，避免 Windows 控制台默认 GBK 导致中文输出乱码
    env.update({"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"})

    run_kwargs: dict[str, Any] = {
        "cwd": str(cwd),
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": ttl,
        "env": env,
    }
    if os.name == "nt":
        run_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    started = time.monotonic()
    timed_out = False
    exit_code: int | None = None
    stdout = ""
    stderr = ""
    try:
        proc = subprocess.run(command, **run_kwargs)
        exit_code = proc.returncode
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", "replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", "replace")
        stderr = (stderr.rstrip() + f"\n运行超时：超过 {ttl} 秒已终止。").strip()
    except FileNotFoundError as exc:
        raise ValueError(f"解释器不可用：{exc}") from exc
    finally:
        try:
            script.unlink(missing_ok=True)
        except OSError:
            pass

    duration_ms = int((time.monotonic() - started) * 1000)
    stdout, stdout_clipped = _clip(stdout.rstrip())
    stderr, stderr_clipped = _clip(stderr.rstrip())

    return {
        "language": kind,
        "language_label": _LABELS[kind],
        "command": f"{Path(command[0]).name} {script.name}",
        "ok": (not timed_out) and exit_code == 0,
        "exit_code": exit_code,
        "stdout": stdout,
        "stderr": stderr,
        "duration_ms": duration_ms,
        "timed_out": timed_out,
        "truncated": stdout_clipped or stderr_clipped,
    }
