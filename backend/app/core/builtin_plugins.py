"""平台内置插件：把平台自身业务能力注册为声明式插件。

这些插件与市场插件、用户自研插件同表同机制（Plugin + Preset.plugin_ids），
区别只在 ``source=builtin``：
- 由平台启动时幂等注册，不在界面上开放「新建/上传」入口；
- 工具声明用 ``capability`` 引用进程内实现（platform_capabilities），
  不经过 HTTP，因此没有额外网络与鉴权开销；
- 默认启用但可随时停用，或从 Preset 的 plugin_ids 中排除，工具列表不会强制膨胀。
"""
from __future__ import annotations

from typing import Any

from .platform_capabilities import CAPABILITIES

BUILTIN_AUTHOR = "Weftrix 平台"
BUILTIN_VERSION = "1.0.0"
# 平台内部能力：声明在插件里（可启停），但不作为可调用工具下发给模型
PLATFORM_ONLY_CAPABILITIES = {"chat_mode_guard"}


def _tool(capability: str) -> dict[str, Any]:
    spec = CAPABILITIES[capability]
    return {
        "name": capability,
        "description": spec["description"],
        "parameters": spec["parameters"],
        "capability": capability,
    }


BUILTIN_PLUGINS: list[dict[str, Any]] = [
    {
        "key": "platform-core",
        "name": "平台核心能力",
        "description": "查询平台信息、最近会话与历史消息检索，让 Agent 能感知平台自身状态。",
        "kind": "tool",
        "system_prompt": (
            "平台已注入内置能力工具（platform_info / list_sessions / search_messages）。"
            "涉及平台版本、会话列表或历史对话内容时，先调用工具获取真实数据，不要编造。"
        ),
        "tools": [_tool("platform_info"), _tool("list_sessions"), _tool("search_messages")],
    },
    {
        "key": "platform-config",
        "name": "平台配置查询",
        "description": "只读查询 Preset 与模型配置，便于回答“当前有哪些预设/模型”等问题。",
        "kind": "tool",
        "system_prompt": (
            "需要了解平台可用的 Preset 或模型配置时，调用 list_presets / list_model_configs，"
            "不要凭印象回答。"
        ),
        "tools": [_tool("list_presets"), _tool("list_model_configs")],
    },
    {
        "key": "platform-ops",
        "name": "平台运维洞察",
        "description": "查询 Token 用量汇总，支撑日常运维问答。",
        "kind": "tool",
        "system_prompt": (
            "用户询问 Token 用量时，调用 usage_summary 获取真实结果，并给出简明结论。"
        ),
        "tools": [_tool("usage_summary")],
    },
    {
        "key": "dsh-agent-teams",
        "name": "多 Agent 协作",
        "description": (
            "队长拆解目标、成员并行执行带依赖的任务并汇总结果；"
            "团队快照落库，可在「多 Agent 协作」看板查看成员分工与任务进度。"
        ),
        "kind": "tool",
        "system_prompt": (
            "平台通过 dsh-agent-teams 插件提供多 Agent 协作能力：agent_teams_status（协作开关与团队统计）、"
            "agent_teams_list_teams（团队列表与任务进度）、agent_teams_team_detail（成员名册与任务图）、"
            "agent_teams_plan（按目标预览任务拆解）。\n"
            "用户想了解多 Agent 分工、任务进度或既往团队结果时，先调用工具读取真实数据，不要编造；"
            "用户要真正发起协作时，提示其在对话中发送「/team <目标>」"
            "（需先在设置 → 能力集成 → 多 Agent 协作中开启）。"
        ),
        "tools": [
            _tool("agent_teams_status"),
            _tool("agent_teams_list_teams"),
            _tool("agent_teams_team_detail"),
            _tool("agent_teams_plan"),
        ],
    },
    {
        "key": "dsh-knowledge-base",
        "name": "知识库检索",
        "description": (
            "对接 RAGFlow / Dify / WeKnora 等外部知识库，"
            "按语义检索运维规范、故障处置手册与团队沉淀经验，为回答提供依据。"
        ),
        "kind": "tool",
        "system_prompt": (
            "平台通过 dsh-knowledge-base 插件提供知识库检索能力：kb_status（对接状态）、"
            "kb_search（按问题检索片段）、kb_list_datasets（可用知识库列表）。\n"
            "涉及运维规范、故障处置步骤、产品文档或团队沉淀经验时，先调用 kb_search 获取真实片段，"
            "再结合片段回答。引用知识库内容时必须在引用处标注来源，格式为"
            "「【知识库：<知识库名>｜文档：<文档名>】」，文档名取工具结果里的 "
            "citation / source 字段；片段不足以回答时明确说明，不要编造来源。"
        ),
        "tools": [
            _tool("kb_search"),
            _tool("kb_status"),
            _tool("kb_list_datasets"),
        ],
    },
    {
        "key": "dsh-web-search",
        "name": "联网搜索",
        "description": (
            "调用设置中配置的搜索引擎（DuckDuckGo / SearXNG / Tavily / Bing / 百度 / 智谱 / 博查）"
            "检索实时网页信息，为回答补充最新事实与来源链接。"
        ),
        "kind": "tool",
        "system_prompt": (
            "平台通过 dsh-web-search 插件提供联网检索能力：web_search（按关键词检索网页）、"
            "web_search_status（查看引擎与开关状态）。\n"
            "涉及最新版本、发布时间、价格、近期新闻等可能超出训练语料的信息时，先调用 web_search；"
            "若对话中已注入【联网搜索】结果，则直接使用，不要重复检索。"
            "引用网页内容时必须在引用处用 Markdown 链接标注来源，格式为 [标题](URL)，"
            "不要编造链接；检索失败或未开启时如实说明。"
        ),
        "tools": [_tool("web_search"), _tool("web_search_status")],
    },
    {
        "key": "chat-mode-guard",
        "name": "Chat 模式写任务识别",
        "description": (
            "由模型自动判断提问是否需要写入/执行等 Agent 能力，"
            "命中后提醒用户是否切换到 Agent 模式，避免 Chat 模式误接写任务。"
        ),
        "kind": "tool",
        "system_prompt": "",
        "tools": [_tool("chat_mode_guard")],
    },
]


# 内置工具组插件：把 fs / office / ssh / shell / ask_user 以插件形式登记，
# 便于统一启停与权限管控。装配切换前，工具仍由 tool_registry 直接提供，
# 这些记录仅声明归属（tools[].builtin_group 标记），不会重复注入模型工具列表。
BUILTIN_TOOL_GROUP_PLUGINS: list[dict[str, Any]] = [
    {
        "key": "dsh-fs-tools",
        "name": "文件工具",
        "description": "会话工作区内的文件列举、读取、写入、删除与目录创建。",
        "namespace": "fs",
    },
    {
        "key": "dsh-office-tools",
        "name": "Office 文档工具",
        "description": "生成与读取 Word、Excel、PPT 等办公文档。",
        "namespace": "office",
    },
    {
        "key": "dsh-ssh-tools",
        "name": "SSH 远程执行",
        "description": "通过 SSH 在远程主机执行白名单命令。",
        "namespace": "ssh",
    },
    {
        "key": "dsh-shell-tools",
        "name": "终端命令",
        "description": "在工作区执行本地终端命令，受联网搜索与权限预设约束。",
        "namespace": "shell",
    },
    {
        "key": "dsh-ask-user",
        "name": "向用户提问",
        "description": "缺少关键参数时弹窗向用户提问并等待回答。",
        "namespace": "ask_user",
    },
]


def _group_tool_declarations(namespace: str) -> list[dict[str, Any]]:
    """把内置工具组的 OpenAI 规格转换为插件工具声明（附 builtin_group 标记）。"""
    from .local_runtime import ASK_USER_TOOL_SPEC
    from .tool_registry import get_builtin

    group = get_builtin(namespace)
    specs = list(group.tool_specs) if group is not None else []
    if namespace == "ask_user":
        specs = [ASK_USER_TOOL_SPEC]

    declarations: list[dict[str, Any]] = []
    for spec in specs:
        function = spec.get("function") or {}
        name = function.get("name")
        if not name:
            continue
        declarations.append(
            {
                "name": name,
                "description": function.get("description", ""),
                "parameters": function.get("parameters") or {"type": "object", "properties": {}},
                "builtin_group": namespace,
            }
        )
    return declarations


def _all_builtin_specs() -> list[dict[str, Any]]:
    """平台能力插件 + 内置工具组插件（工具组在写入时才解析工具清单）。"""
    entries = list(BUILTIN_PLUGINS)
    for group in BUILTIN_TOOL_GROUP_PLUGINS:
        entries.append(
            {
                "key": group["key"],
                "name": group["name"],
                "description": group["description"],
                "kind": "tool",
                "system_prompt": "",
                "tools": _group_tool_declarations(group["namespace"]),
            }
        )
    return entries


BUILTIN_TOOL_GROUP_KEYS: list[str] = [group["key"] for group in BUILTIN_TOOL_GROUP_PLUGINS]


def _builtin_tool_group_ids(db: Any) -> dict[str, str]:
    """key → Plugin.id（Preset.plugin_ids 存的是插件 id 而非 key）。"""
    from ..models import Plugin

    rows = db.query(Plugin).filter(Plugin.key.in_(BUILTIN_TOOL_GROUP_KEYS)).all()
    return {row.key: row.id for row in rows}


def migrate_preset_plugin_ids(db: Any) -> dict[str, list[str]]:
    """把 5 个内置工具组插件补进显式声明 plugin_ids 的 Preset（幂等）。

    plugin_ids 为 NULL 的 Preset 表示继承全部启用插件，无需迁移；
    [] 表示明确不启用任何插件，按整改计划同样补齐内置工具插件，保证切换 on 后工具不消失。
    """
    from ..models import Preset

    by_key = _builtin_tool_group_ids(db)
    if not by_key:
        return {"updated": []}
    updated: list[str] = []
    for preset in db.query(Preset).all():
        if preset.plugin_ids is None:
            continue
        current = list(preset.plugin_ids or [])
        missing = [
            by_key[key]
            for key in BUILTIN_TOOL_GROUP_KEYS
            if key in by_key and by_key[key] not in current
        ]
        if not missing:
            continue
        preset.plugin_ids = [*current, *missing]
        updated.append(preset.name)
    if updated:
        db.commit()
    return {"updated": updated}


def audit_preset_plugin_bindings(db: Any) -> list[str]:
    """AIOPS_TOOL_PLUGIN_GATE=on 时自检：显式 Preset 是否缺内置工具插件绑定。"""
    from ..config import settings

    mode = (getattr(settings, "tool_plugin_gate", "off") or "off").strip().lower()
    if mode != "on":
        return []
    from ..models import Preset

    by_key = _builtin_tool_group_ids(db)
    warnings: list[str] = []
    missing_keys = [key for key in BUILTIN_TOOL_GROUP_KEYS if key not in by_key]
    if missing_keys:
        warnings.append(f"插件表中缺少内置工具插件记录: {missing_keys}")
    for preset in db.query(Preset).all():
        if preset.plugin_ids is None:
            continue
        current = set(preset.plugin_ids or [])
        absent = [
            key
            for key in BUILTIN_TOOL_GROUP_KEYS
            if key in by_key and by_key[key] not in current
        ]
        if absent:
            warnings.append(
                f"Preset「{preset.name}」未绑定 {absent}，on 模式下对应工具不会下发"
            )
    return warnings


def seed_builtin_plugins(db: Any) -> dict[str, list[str]]:
    """幂等注册内置插件：已存在的 key 不覆盖（保留用户启停状态与编辑结果）。"""
    from ..models import Plugin

    created: list[str] = []
    existing = {
        key for (key,) in db.query(Plugin.key).filter(Plugin.source == "builtin").all()
    }
    for spec in _all_builtin_specs():
        if spec["key"] in existing:
            continue
        db.add(
            Plugin(
                **spec,
                author=BUILTIN_AUTHOR,
                version=BUILTIN_VERSION,
                source="builtin",
                enabled=True,
            )
        )
        created.append(spec["key"])
    if created:
        db.commit()
    return {"created": created}
