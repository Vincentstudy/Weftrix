"""视觉大模型（VLM）能力：为知识库图片生成中文描述（参考 WeKnora 的图像理解流程）。

知识库开启多模态后，上传文档中的图片/直接上传的图片会交给视觉模型生成描述，
描述文本与正文一起切片入库，从而让图片内容也可被检索。
"""
from __future__ import annotations

import base64
import re
from typing import Any

import httpx

from ..models import ModelConfig

# 只支持图像理解、不支持图像生成的模型名特征
_VISION_TOKENS = {
    "vl",
    "vlm",
    "vision",
    "visual",
    "omni",
    "multimodal",
    "llava",
    "internvl",
    "pixtral",
    "minicpmv",
}
_VISION_KEYWORDS = (
    "gpt-4o",
    "gpt-4.1",
    "gpt-5",
    "claude-3",
    "claude-4",
    "gemini",
    "glm-4v",
    "qwen-vl",
    "qwen2-vl",
    "qwen2.5-vl",
    "qwen3-vl",
    "minicpm-v",
    "vista",
)
# 纯图像生成模型（不能做图像理解），从可选列表剔除
_GENERATION_KEYWORDS = (
    "flux",
    "dall",
    "stable-diffusion",
    "midjourney",
    "qwen-image",
    "sdxl",
    "sd3",
    "image-gen",
    "imagen",
)

CAPTION_PROMPT = (
    "你是文档图像解析助手。请用中文详细描述这张图片：先说明图片类型与主题，"
    "再按顺序列出关键文字、数据指标、流程步骤、图表趋势或界面元素；"
    "看不清的内容不要臆造。请控制在 300 字以内，直接输出描述正文。"
)


class VlmError(RuntimeError):
    """视觉模型调用失败。"""


def is_vision_model(model: str) -> bool:
    """按模型名判断是否具备图像理解能力。"""
    name = (model or "").strip().lower()
    if not name:
        return False
    if any(keyword in name for keyword in _GENERATION_KEYWORDS):
        return False
    tokens = set(re.split(r"[^a-z0-9]+", name))
    if tokens & _VISION_TOKENS:
        return True
    return any(keyword in name for keyword in _VISION_KEYWORDS)


def list_vision_models(db: Any) -> list[dict[str, Any]]:
    """给前端下拉用的视觉模型列表（不含密钥）。"""
    rows = db.query(ModelConfig).order_by(ModelConfig.created_at).all()
    result: list[dict[str, Any]] = []
    for row in rows:
        if not is_vision_model(row.model):
            continue
        result.append(
            {
                "id": row.id,
                "name": row.name,
                "provider": row.provider,
                "model": row.model,
                "is_default": bool(row.is_active),
            }
        )
    return result


def _join_content(content: Any) -> str:
    """兼容 OpenAI content 为字符串或分段数组两种返回。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(parts)
    return ""


async def describe_image(
    model: ModelConfig, image_bytes: bytes, mime: str, timeout: float = 60.0
) -> str:
    """调用视觉模型生成图片描述；失败抛 VlmError。"""
    base_url = (model.base_url or "").strip()
    if not base_url:
        raise VlmError(f"视觉模型 {model.name} 未配置 base_url，无法调用")
    url = f"{base_url.rstrip('/')}/chat/completions"
    data_uri = f"data:{mime};base64,{base64.b64encode(image_bytes).decode('ascii')}"
    payload: dict[str, Any] = {
        "model": model.model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": CAPTION_PROMPT},
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            }
        ],
        "stream": False,
        "max_tokens": min(int(model.max_tokens or 512), 1024),
    }
    headers = {"Authorization": f"Bearer {model.api_key or ''}"}
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload, headers=headers)
    except Exception as exc:  # noqa: BLE001 - 网络/超时统一转为可读错误
        raise VlmError(f"视觉模型请求失败：{exc}") from exc
    if resp.status_code >= 400:
        raise VlmError(f"视觉模型返回 HTTP {resp.status_code}：{resp.text[:200]}")
    try:
        body = resp.json()
        content = body["choices"][0]["message"]["content"]
    except Exception as exc:  # noqa: BLE001 - 非标准响应
        raise VlmError(f"视觉模型响应格式异常：{resp.text[:200]}") from exc
    text = _join_content(content).strip()
    if not text:
        raise VlmError("视觉模型返回了空描述")
    return text
