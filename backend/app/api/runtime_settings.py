"""运行时设置 API：查看 / 切换 SDK（dsh）与本地运行时。

切换只影响后续新发起的对话；已建立的 dsh 进程会在空闲回收后按新模式重建。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..core import dsh_capabilities, runtime_mode
from ..core.dsh_runtime import reset_sdk_cooldown, sdk_runtime_usable

router = APIRouter(prefix="/api/runtime", tags=["runtime"])


class RuntimeSettingIn(BaseModel):
    mode: str


@router.get("/settings")
def get_settings() -> dict:
    """当前运行模式与 SDK 可用性（用于设置界面展示）。"""
    return _snapshot()


@router.put("/settings")
def update_settings(body: RuntimeSettingIn) -> dict:
    try:
        runtime_mode.set_runtime_mode(body.mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # 用户显式重新选择 SDK：清除启动失败冷却，允许立即重试冷启动
    if (body.mode or "").strip().lower() == "sdk":
        reset_sdk_cooldown()
    return _snapshot()


def _snapshot() -> dict:
    mode = runtime_mode.get_runtime_mode()
    return {
        "mode": mode,
        "env_default": runtime_mode.env_default_mode(),
        "sdk_available": dsh_capabilities.sdk_available(),
        "sdk_usable": sdk_runtime_usable(),
        "modes": [
            {
                "value": "local",
                "label": "本地运行时",
                "description": "平台内置 Agent 循环：首字更快、逐字流式输出；不支持 dsh 技能与原生沙箱。",
            },
            {
                "value": "sdk",
                "label": "SDK 运行时（dsh）",
                "description": "能力最完整：内置沙箱、技能体系与 AGENTS.md 上下文；单轮耗时较长，整段返回。",
            },
        ],
    }
