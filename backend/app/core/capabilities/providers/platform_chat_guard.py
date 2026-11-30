"""Chat 模式写任务识别能力（平台内部使用，不作为可调用工具下发给模型）。"""
from __future__ import annotations

import json
import logging
from typing import Any

from ..registry import capability
from ._platform_shared import PLUGIN_CHAT_GUARD, _params

_log = logging.getLogger(__name__)

_GUARD_SYSTEM_PROMPT = (
    "你是任务路由器，判断用户这句话是否需要「写入 / 执行」类能力才能完成。\n"
    "需要 Agent 能力：新建或修改文件、保存/导出文档、写代码并运行、执行命令、部署、安装、"
    "操作远程主机/数据库/工单、生成 PPT/Word/Excel 并交付文件等。\n"
    "不需要 Agent 能力：知识问答、概念解释、方案讨论、分析已提供的内容、纯文本改写且不保存等。\n"
    "只输出一行 JSON，不要输出其它内容："
    '{"needs_agent": true 或 false, "category": "类别", "reason": "不超过 40 字的中文理由"}'
)


def _parse_json_object(raw: str) -> dict[str, Any] | None:
    """从模型输出中提取第一个 JSON 对象，兼容前后夹杂解释文字。"""
    decoder = json.JSONDecoder()
    for index, char in enumerate(raw or ""):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(raw[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


@capability(
    "chat_mode_guard",
    kind="platform",
    title="Chat 模式写任务识别",
    plugin_key=PLUGIN_CHAT_GUARD,
    metadata={
        "description": (
            "判断用户提问是否需要写入/执行等 Agent 能力，"
            "供 Chat 模式自动识别并建议切换到 Agent 模式（平台内部使用）"
        ),
        "parameters": _params(
            {"text": {"type": "string", "description": "用户本轮的提问内容"}}, ["text"]
        ),
    },
)
def chat_mode_guard(args: dict[str, Any]) -> dict[str, Any]:
    """用当前模型判断提问是否需要 Agent 的写入/执行能力。

    缺少可用模型或调用失败时一律返回 needs_agent=false，保证 Chat 正常问答。
    """
    text = str(args.get("text") or "").strip()
    if not text:
        return {"needs_agent": False, "category": "", "reason": ""}
    base_url = str(args.get("base_url") or "").rstrip("/")
    api_key = str(args.get("api_key") or "")
    model = str(args.get("model") or "")
    if not base_url or not api_key or not model:
        return {"needs_agent": False, "category": "", "reason": ""}

    import httpx

    payload = {
        "model": model,
        "stream": False,
        "temperature": 0,
        "max_tokens": 200,
        "messages": [
            {"role": "system", "content": _GUARD_SYSTEM_PROMPT},
            {"role": "user", "content": text[:2000]},
        ],
    }
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
        content = (
            ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        )
    except Exception:  # noqa: BLE001 - 识别失败不阻断对话
        _log.warning("Chat 模式写任务识别调用失败，按纯对话继续", exc_info=True)
        return {"needs_agent": False, "category": "", "reason": ""}

    parsed = _parse_json_object(str(content))
    if not parsed:
        return {"needs_agent": False, "category": "", "reason": ""}
    return {
        "needs_agent": bool(parsed.get("needs_agent")),
        "category": str(parsed.get("category") or "")[:40],
        "reason": str(parsed.get("reason") or "")[:120],
    }
