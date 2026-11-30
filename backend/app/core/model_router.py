"""模型调度器：根据用户输入特征自动选择最合适的模型。

调度策略（按优先级）：
  1. 视觉/视频请求（含图片附件、文本触发视觉/视频关键词）→ 对应多模态模型
  2. 复杂推理请求（运维诊断/架构设计/长篇综述）→ 大上下文 + 强推理模型
  3. 常规请求（问答/代码小片段）→ 快模型
  4. 回退 → 激活列表里的第一个模型
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from ..models import ModelConfig

logger = logging.getLogger(__name__)

# Auto 模式的魔法 id，前端存到 session.model_config_id 触发调度
AUTO_MODEL_ID = "__auto__"


def _is_usable(m: ModelConfig) -> bool:
    """判断一个模型配置是否真的可用（避免调度到缺少凭据的配置导致无响应）。

    - 当前默认（is_active）一定纳入候选，用户已显式选择；
    - 非默认配置必须自带凭据（api_key）或自定义端点（base_url）才纳入；
    - 既未激活、又无 key/base_url 的占位配置（如刚建好的空壳）直接排除。
    """
    if m.is_active:
        return True
    return bool((m.api_key or "").strip()) or bool((m.base_url or "").strip())


def _available_models(db: Session) -> list[ModelConfig]:
    """返回可用于 Auto 调度的候选模型（按「默认项优先、创建时间靠前」排序）。"""
    all_models = db.query(ModelConfig).order_by(ModelConfig.created_at).all()
    usable = [m for m in all_models if _is_usable(m)]
    if not usable:
        usable = all_models
    # 默认（已激活）模型优先，保证同类选择时优先用用户设定
    usable.sort(key=lambda m: (not m.is_active,))
    return usable


def _video_models(models: list[ModelConfig]) -> list[ModelConfig]:
    """筛选支持视频生成的模型（model 名含 video/wan/vidu/kling 等）。"""
    keywords = ("video", "wan", "vidu", "kling", "runway", "sora", "gen-2", "gen2", "pika", "animate")
    out: list[ModelConfig] = []
    for m in models:
        name = (m.model or "").lower()
        if any(k in name for k in keywords):
            out.append(m)
    return out


def _image_models(models: list[ModelConfig]) -> list[ModelConfig]:
    """筛选支持图像生成/理解的模型（model 名含 image/vision/vl/multimodal）。"""
    keywords = ("image", "vision", "vl", "omni", "multimodal", "gpt-4o", "qwen-image", "flux", "dall", "sd", "stable-diffusion", "midjourney")
    out: list[ModelConfig] = []
    for m in models:
        name = (m.model or "").lower()
        if any(k in name for k in keywords):
            out.append(m)
    # 排除已经归为视频模型的（有些 video 模型也含 image）
    video_ids = {m.id for m in _video_models(models)}
    out = [m for m in out if m.id not in video_ids]
    return out


def _text_models(models: list[ModelConfig]) -> list[ModelConfig]:
    """筛选可对话的文本模型（排除图像/视频，以及嵌入/重排等非对话模型）。"""
    media_ids = {m.id for m in _image_models(models)} | {m.id for m in _video_models(models)}
    # 嵌入 / 重排 / 语音类模型不能用于对话：被调度到会直接返回模型调用失败
    non_chat = ("embedding", "embed", "rerank", "moderation", "whisper", "tts", "asr", "speech")
    return [
        m
        for m in models
        if m.id not in media_ids
        and not any(k in (m.model or "").lower() for k in non_chat)
    ]


# ---------- 关键词集合 ----------

# 复杂推理关键词
_COMPLEX_KEYWORDS = frozenset(
    (
        # 运维场景
        "架构", "设计", "诊断", "排查", "故障", "根因", "分析", "规划", "优化",
        "性能", "高可用", "分布式", "微服务", "链路追踪", "时序", "告警",
        # 通用场景
        "对比", "优缺点", "原理", "机制", "流程", "架构图", "拓扑",
        # 英文
        "architecture", "diagnose", "analysis", "troubleshoot", "root cause",
        "deep dive", "design pattern", "benchmark", "optimization",
    )
)

# 快速请求关键词
_QUICK_KEYWORDS = frozenset(
    (
        "什么是", "怎么", "如何", "请问", "帮我", "列出", "简单", "简述",
        "what", "how", "quick", "short", "brief", "hello", "hi",
    )
)

# 图像请求关键词（触发 image 模型）
_IMAGE_TRIGGERS = frozenset(
    (
        # 中文
        "画图", "画一张", "绘制", "生成图片", "生成图像", "生成图", "做图", "作图",
        "图片", "图像", "海报", "封面", "头像", "插画", "壁纸", "照片",
        "生成一张", "帮我画", "画一个",
        "icon", "logo", "示意图", "流程图", "架构图", "拓扑图",
        # 英文
        "generate image", "generate picture", "draw", "create image", "create picture",
        "picture", "photo", "poster", "illustration", "wallpaper", "drawing",
        "avatar", "cover image",
    )
)

# 视频请求关键词（触发 video 模型）
_VIDEO_TRIGGERS = frozenset(
    (
        # 中文
        "生成视频", "做视频", "做一个视频", "生成一个视频", "创建视频",
        "视频生成", "视频制作", "短视频", "短片", "动画视频", "动效视频",
        "视频", "动画", "动漫", "动效",
        "剪辑", "合成视频",
        # 英文
        "generate video", "create video", "make video", "video generation",
        "video clip", "short video", "animation", "animated", "animate",
        "cinematic",
    )
)


# 视频关键词在文本中出现的权重（命中 1 个就触发）
_VIDEO_STRONG_KEYWORDS = frozenset(
    ("生成视频", "做视频", "创建视频", "视频生成", "短视频", "generate video", "create video", "make video")
)


class RouteResult:
    """调度结果：模型配置 + 选择标签 + 决策原因（给前端展示用）。"""

    __slots__ = ("model", "choice", "reason")

    def __init__(self, model: ModelConfig | None, choice: str, reason: str) -> None:
        self.model = model
        self.choice = choice  # "video" | "visual" | "strong" | "fast" | "default"
        self.reason = reason


def route(db: Session, text: str, has_images: bool = False, has_team: bool = False) -> RouteResult:
    """选择最合适的模型配置。"""
    models = _available_models(db)
    if not models:
        return RouteResult(None, "default", "无可用模型")

    text_models = _text_models(models)
    image_models = _image_models(models)
    video_models = _video_models(models)
    lower = text.lower().strip()

    # ========================================
    # 1. 视频请求（优先级最高：视频模型比图片更稀有，先匹配）
    # ========================================
    video_hit_count = sum(1 for k in _VIDEO_TRIGGERS if k in lower)
    video_strong_hit = any(k in lower for k in _VIDEO_STRONG_KEYWORDS)

    if video_hit_count >= 1 and video_models:
        logger.info("[model_router] video keyword hit=%d → %s", video_hit_count, video_models[0].model)
        return RouteResult(video_models[0], "video", f"命中视频生成关键词")

    # 没有视频模型但有视频意图 → 降级到图片模型（如果有的话）或文本模型
    if video_hit_count >= 1 and not video_models:
        logger.info("[model_router] video intent but no video model, fallback to image/text")
        # 继续往下走，让图片或文本处理

    # ========================================
    # 2. 视觉请求
    # ========================================
    if has_images:
        if image_models:
            logger.info("[model_router] visual (has_images) → %s", image_models[0].model)
            return RouteResult(image_models[0], "visual", "视觉请求（含图片）")
        logger.warning("[model_router] visual request but no image model active")

    image_hit_count = sum(1 for k in _IMAGE_TRIGGERS if k in lower)
    if image_hit_count >= 1 and image_models:
        logger.info("[model_router] visual keyword hit=%d → %s", image_hit_count, image_models[0].model)
        return RouteResult(image_models[0], "visual", f"命中图片生成关键词 ({image_hit_count} 个)")

    # ========================================
    # 3. 如果只有视频/图片模型可用
    # ========================================
    if not text_models:
        if image_models:
            return RouteResult(image_models[0], "default", "仅图像模型可用")
        if video_models:
            return RouteResult(video_models[0], "default", "仅视频模型可用")
        return RouteResult(models[0], "default", "仅多模态模型可用")

    # ========================================
    # 4. 文本模型评分
    # ========================================
    complex_score = sum(1 for k in _COMPLEX_KEYWORDS if k in lower)
    quick_score = sum(1 for k in _QUICK_KEYWORDS if k in lower)
    long_text = len(text) > 400
    short_text = len(text) < 40
    team_bonus = 2 if has_team else 0

    def strength_key(m: ModelConfig) -> tuple:
        name = (m.model or "").lower()
        score = 0
        for kw in ("max", "pro", "27b", "4o", "reasoning", "thinking"):
            if kw in name:
                score += 1
        return (score, name)

    ranked = sorted(text_models, key=strength_key, reverse=True)
    strong = ranked[0]
    fast = ranked[-1]

    # ---- 决策 ----
    need_strong = False
    strong_reason = ""
    if team_bonus > 0:
        need_strong = True
        strong_reason = "多 Agent 协作模式"
    elif complex_score >= 3:
        need_strong = True
        strong_reason = f"命中 {complex_score} 个复杂关键词"
    elif complex_score >= 2 and long_text:
        need_strong = True
        strong_reason = f"命中 {complex_score} 个复杂关键词 + 长文本"
    elif quick_score == 0 and long_text and complex_score >= 1:
        need_strong = True
        strong_reason = "长文本 + 复杂关键词 + 无快速意图"

    is_quick = short_text or (not long_text and quick_score >= 1)

    if need_strong:
        logger.info(
            "[model_router] → strong [%s] (complex=%s, team=%s, long=%s)",
            strong.model, complex_score, team_bonus, long_text,
        )
        return RouteResult(strong, "strong", strong_reason)

    if is_quick:
        logger.info(
            "[model_router] → fast [%s] (short=%s, quick=%s)",
            fast.model, short_text, quick_score,
        )
        why = "短文本请求" if short_text else "快速意图"
        return RouteResult(fast, "fast", why)

    logger.info(
        "[model_router] → fast (default, len=%s, complex=%s, quick=%s)",
        len(text), complex_score, quick_score,
    )
    return RouteResult(fast, "fast", "日常请求（默认速度优先）")


def describe_choice(m: ModelConfig | None) -> str:
    """返回一句人类可读的调度说明，用于 run/start 事件里告诉前端用了哪个模型。"""
    if m is None:
        return "auto → (无可用模型)"
    return f"auto → {m.name} ({m.provider} · {m.model})"
