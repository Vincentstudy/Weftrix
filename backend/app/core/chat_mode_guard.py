"""Chat 模式写任务识别：由智能体自己判断是否需要切换到 Agent。

不再在前端回车时用关键词弹窗，而是本轮运行开始后调用内置插件能力
``chat_mode_guard``（插件 key：chat-mode-guard）让模型判断：
- 纯问答/解释 → 继续 Chat；
- 需要写文件、执行命令等 → 发出 ``mode/suggest`` 事件，提示用户切换 Agent 模式。
插件被停用或模型不可用时一律放行，保证 Chat 正常问答。
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from ..models import Plugin
from .platform_capabilities import dispatch

log = logging.getLogger(__name__)

GUARD_PLUGIN_KEY = "chat-mode-guard"

# Chat 模式统一提示词：本地运行时与 SDK 运行时共用，确保两边行为一致
CHAT_MODE_RULES = (
    "\n\n【模式：Chat 聊天助手】本轮为纯对话模式，不具备任何工具调用能力。"
    "不要声称调用了工具，也不要编造执行结果；"
    "若用户要求执行实际操作（登录主机、读写文件、查询监控、运行脚本等），"
    "说明当前处于 Chat 模式，并建议切换到 Agent 智能体再试。"
)


def guard_capability(db: Any) -> str | None:
    """读取守卫插件声明的能力名；插件不存在或被停用时返回 None。"""
    row = db.query(Plugin).filter(Plugin.key == GUARD_PLUGIN_KEY).first()
    if row is None or not row.enabled:
        return None
    for tool in row.tools or []:
        capability = str((tool or {}).get("capability") or "")
        if capability:
            return capability
    return None


async def detect_write_task(db: Any, context: Any, text: str) -> dict[str, Any] | None:
    """识别本轮提问是否需要 Agent 的写/执行能力，命中时返回建议信息。"""
    if not (text or "").strip():
        return None
    capability = guard_capability(db)
    if not capability:
        return None
    params = getattr(context, "model_params", None)
    args = {
        "text": text,
        "model": getattr(params, "model", "") or "",
        "base_url": getattr(params, "base_url", "") or "",
        "api_key": getattr(params, "api_key", "") or "",
    }
    try:
        raw = await asyncio.to_thread(dispatch, capability, args)
        data = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:  # noqa: BLE001 - 识别失败不能阻断对话
        log.warning("Chat 模式写任务识别失败，已按纯对话放行", exc_info=True)
        return None
    if not isinstance(data, dict) or not data.get("needs_agent"):
        return None

    reason = str(data.get("reason") or "").strip()
    return {
        "reason": reason or "该任务需要写入文件或执行命令",
        "category": str(data.get("category") or "").strip(),
        "text": text,
        "message": (
            "这个任务需要写入文件或执行命令，Chat 模式只做对话、不会调用工具。"
            + (f"（{reason}）" if reason else "")
            + "要切换到 Agent 模式继续吗？"
        ),
    }
