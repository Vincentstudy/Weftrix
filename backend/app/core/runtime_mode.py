"""运行时模式（sdk / local）的持久化与进程内缓存。

环境变量 AIOPS_DSH_RUNTIME_MODE 提供默认值；在设置界面切换后写入
runtime_settings 表并优先生效，免去改环境变量 + 重启才能切换的麻烦。
"""
from __future__ import annotations

from app.config import settings
from app.database import SessionLocal

VALID_MODES = ("sdk", "local")
# 环境变量还支持 auto（缺失 SDK/CLI 时自动回退本地运行时）；界面只提供 sdk / local
_ENV_MODES = (*VALID_MODES, "auto")

_cached: str | None = None
_loaded = False


def env_default_mode() -> str:
    """环境变量配置的默认模式（缺省/非法值按 local 处理，本地运行时无需 dsh）。"""
    mode = (settings.dsh_runtime_mode or "local").strip().lower()
    return mode if mode in _ENV_MODES else "local"


def get_runtime_mode() -> str:
    """当前生效的运行时模式：界面选择优先，其次环境变量默认值。"""
    global _cached, _loaded
    if not _loaded:
        _loaded = True
        _cached = _load()
    return _cached or env_default_mode()


def _load() -> str:
    try:
        from app.models import RuntimeSetting

        db = SessionLocal()
        try:
            row = db.get(RuntimeSetting, "default")
            mode = (row.mode or "").strip().lower() if row else ""
            return mode if mode in VALID_MODES else ""
        finally:
            db.close()
    except Exception:
        # 首次启动建表前 / 数据库异常时退回环境变量默认值，不影响对话
        return ""


def set_runtime_mode(mode: str) -> str:
    """保存运行时模式；下一轮对话生效（已建立的运行时进程不受影响）。"""
    normalized = (mode or "").strip().lower()
    if normalized not in VALID_MODES:
        raise ValueError("mode 仅支持 sdk / local")
    from app.models import RuntimeSetting

    db = SessionLocal()
    try:
        row = db.get(RuntimeSetting, "default")
        if row is None:
            db.add(RuntimeSetting(id="default", mode=normalized))
        else:
            row.mode = normalized
        db.commit()
    finally:
        db.close()
    reset_runtime_mode_cache(normalized)
    return normalized


def reset_runtime_mode_cache(mode: str | None = None) -> None:
    """清空缓存（测试或切换后调用）；传入 mode 时直接作为新缓存值。"""
    global _cached, _loaded
    if mode in VALID_MODES:
        _cached = mode
        _loaded = True
    else:
        _cached = None
        _loaded = False
