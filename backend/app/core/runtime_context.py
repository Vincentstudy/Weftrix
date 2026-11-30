"""运行时上下文构建：会话绑定的模型配置 / Preset + MCP patch。"""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import ChatSession, ModelConfig, Preset
from . import memory_service, model_router
from .dsh_runtime import ModelParams, RuntimeContext
from .mcp_registry import allowed_mcp_servers, load_patches_for_preset
from .plugins import (
    allowed_plugins,
    assemble_builtin_tool_specs,
    build_prompt_fragment,
    build_tool_specs,
)
from .skills import bound_skills, build_skill_fragment

# DeepSeek 官方路由（服务端搜索 / 官方模型）使用的 provider 取值
DEEPSEEK_ROUTE_PROVIDERS = ("deepseek-official", "deepseek-account")


def resolve_deepseek_search_key(db: Session, params: ModelParams | None = None) -> str:
    """查找可用于 DeepSeek Search API 的 Key。

    依次尝试：当前模型本身（DeepSeek 路由）→ 任一已配置 Key 的 DeepSeek 模型配置。
    平台目前没有独立的搜索凭据表，DeepSeek 模型配置就是唯一可复用的入口。
    """
    if params is not None and params.provider in DEEPSEEK_ROUTE_PROVIDERS:
        key = (params.api_key or "").strip()
        if key:
            return key
    rows = (
        db.query(ModelConfig)
        .filter(ModelConfig.provider.in_(DEEPSEEK_ROUTE_PROVIDERS))
        .order_by(ModelConfig.is_active.desc())
        .all()
    )
    for row in rows:
        key = (row.api_key or "").strip()
        if key:
            return key
    return ""


def build_runtime_context(
    db: Session,
    session: ChatSession,
    text: str = "",
    has_images: bool = False,
    has_team: bool = False,
) -> RuntimeContext:
    """按会话绑定的模型配置/Preset（缺省回退到全局激活项）构建运行时上下文。

    当 session.model_config_id == "__auto__" 时，调用模型调度器根据输入特征选择。
    """
    auto_routed = False
    auto_choice: str | None = None
    auto_reason: str | None = None
    if session.model_config_id == model_router.AUTO_MODEL_ID:
        r = model_router.route(db, text, has_images=has_images, has_team=has_team)
        model_cfg = r.model
        auto_choice = r.choice
        auto_reason = r.reason
        auto_routed = True
    else:
        model_cfg = db.get(ModelConfig, session.model_config_id) if session.model_config_id else None
        if model_cfg is None:
            model_cfg = db.query(ModelConfig).filter(ModelConfig.is_active.is_(True)).first()

    preset = db.get(Preset, session.preset_id) if session.preset_id else None
    if preset is None:
        preset = db.query(Preset).filter(Preset.is_active.is_(True)).first()

    params = ModelParams()
    if model_cfg is not None:
        params = ModelParams(
            provider=model_cfg.provider,
            model=model_cfg.model,
            base_url=model_cfg.base_url,
            api_key=model_cfg.api_key,
            reasoning_effort=model_cfg.reasoning_effort,
            max_tokens=model_cfg.max_tokens,
        )

    # MCP 按 Preset 启用范围过滤：patch 与工具白名单都只含该 Preset 允许的服务器
    allowed_servers = allowed_mcp_servers(db, preset)
    # 插件同样按 Preset 过滤：只注入该 Preset 启用的插件指令与工具
    allowed_plugin_list = allowed_plugins(db, preset)

    ctx = RuntimeContext(
        model_params=params,
        system_prompt=preset.system_prompt if preset else "",
        workspace_dir=session.workspace_dir,
        patches=load_patches_for_preset(db, preset),  # 每次 run 重新生成本 Preset 的 patch
        mcp_server_names=tuple(s.name for s in allowed_servers),
        plugin_prompt=build_prompt_fragment(allowed_plugin_list),
        plugin_tools=build_tool_specs(allowed_plugin_list),
        builtin_tool_specs=assemble_builtin_tool_specs(db, preset),
        kb_dataset_id=preset.kb_dataset_id if preset else None,
        kb_dataset_name=preset.kb_dataset_name if preset else None,
        citation_enabled=preset.citation_enabled if preset else True,
        deepseek_search_key=resolve_deepseek_search_key(db, params),
    )
    # 绑定了知识库时，明确告知模型检索范围；来源标注要求仅在预设开启「输出来源引用」时注入
    if ctx.kb_dataset_id:
        scope_name = ctx.kb_dataset_name or ctx.kb_dataset_id
        ctx.system_prompt = (
            f"{ctx.system_prompt}\n\n【知识库范围】当前预设仅绑定知识库「{scope_name}」，"
            "kb_search 只能在该知识库内检索。"
        ).strip()
        if ctx.citation_enabled:
            ctx.system_prompt = (
                f"{ctx.system_prompt}\n"
                "【来源标注】凡使用 kb_search 结果回答，必须在引用内容后标注来源，"
                "格式为「【知识库：<知识库名>｜文档：<文档名>】」，"
                "文档名取工具结果中的 citation / source 字段，禁止省略或编造来源。"
            ).strip()
    # 技能注入：只注入该 Preset 绑定且启用的技能，直接并入系统提示词，
    # 因此 Chat / Agent 模式与本地 / SDK 运行时表现一致；未绑定预设不受影响
    skill_fragment = build_skill_fragment(bound_skills(db, preset))
    if skill_fragment:
        ctx.system_prompt = f"{(ctx.system_prompt or '').rstrip()}{skill_fragment}".strip()
    # auto 调度标记：run/start 事件里会用这个告诉前端「选了哪个模型 / 为什么」
    ctx.auto_routed = auto_routed
    ctx.auto_model_name = model_router.describe_choice(model_cfg) if auto_routed else None
    ctx.auto_choice = auto_choice
    ctx.auto_reason = auto_reason

    # 长期记忆注入：仅当平台开启记忆、且会话归属用户有相关记忆时拼接提示词
    memory_block, memory_count = memory_service.build_prompt_block(
        db, session.user_id or "", text
    )
    if memory_block:
        base = (ctx.system_prompt or "").rstrip()
        ctx.system_prompt = f"{base}\n\n{memory_block}".strip()
    ctx.memory_injected = memory_count
    return ctx
