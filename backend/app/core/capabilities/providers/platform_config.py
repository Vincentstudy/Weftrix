"""平台配置只读能力：Preset 与模型配置查询。"""
from __future__ import annotations

from typing import Any

from ..registry import capability
from ._platform_shared import EMPTY_PARAMS, PLUGIN_CONFIG, SessionLocal


@capability(
    "list_presets",
    kind="platform",
    title="Preset 列表",
    plugin_key=PLUGIN_CONFIG,
    metadata={
        "description": "列出平台全部 Preset（名称、模式、描述、是否激活）",
        "parameters": EMPTY_PARAMS,
    },
)
def list_presets(_args: dict[str, Any]) -> list[dict[str, Any]]:
    """全部 Preset（名称、描述、模式、是否激活）。"""
    from ....models import Preset

    with SessionLocal() as db:
        rows = db.query(Preset).order_by(Preset.created_at).all()
        return [
            {
                "name": p.name,
                "mode": p.mode,
                "description": p.description,
                "is_active": p.is_active,
            }
            for p in rows
        ]


@capability(
    "list_model_configs",
    kind="platform",
    title="模型配置列表",
    plugin_key=PLUGIN_CONFIG,
    metadata={
        "description": "列出平台全部模型配置（不含密钥等敏感字段）",
        "parameters": EMPTY_PARAMS,
    },
)
def list_model_configs(_args: dict[str, Any]) -> list[dict[str, Any]]:
    """全部模型配置（不含 api_key / base_url 等敏感字段）。"""
    from ....models import ModelConfig

    with SessionLocal() as db:
        rows = db.query(ModelConfig).order_by(ModelConfig.created_at).all()
        return [
            {
                "name": m.name,
                "provider": m.provider,
                "model": m.model,
                "reasoning_effort": m.reasoning_effort,
                "max_tokens": m.max_tokens,
                "is_active": m.is_active,
            }
            for m in rows
        ]
