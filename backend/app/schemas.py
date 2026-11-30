"""Pydantic 请求/响应模型（API 层契约）。"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, PlainSerializer, ValidationInfo, field_validator

# SQLite 不保存时区，读出来是 naive datetime（实际存的是 UTC）。
# 响应序列化时统一补上 UTC 偏移，前端 new Date() 才能正确换算成本地时间。
UtcDatetime = Annotated[
    datetime,
    PlainSerializer(
        lambda v: (
            v.replace(tzinfo=UTC) if v.tzinfo is None else v.astimezone(UTC)
        ).isoformat(),
        return_type=str,
    ),
]


# ---------- 通用 ----------
class ORMModel(BaseModel):
    model_config = {"from_attributes": True}


# ---------- 模型配置 ----------
class ModelConfigIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    provider: str = "deepseek-official"
    model: str = "deepseek-v4-flash"
    base_url: str | None = None
    api_key: str | None = None
    reasoning_effort: Literal["low", "medium", "high", "max"] | None = None
    max_tokens: int | None = Field(default=None, gt=0)


class ModelConfigOut(ModelConfigIn, ORMModel):
    id: str
    is_active: bool
    created_at: UtcDatetime


# ---------- 第三方厂商接入 ----------
class ProviderOptionOut(BaseModel):
    """下拉可选的厂商，附带该厂商常用模型。"""

    provider: str
    label: str
    base_url: str
    models: list[str] = Field(default_factory=list)


class ProviderConnectIn(BaseModel):
    """一键接入：识别后的厂商 + 选定模型，落库为模型配置。"""

    api_key: str = Field(min_length=8, max_length=4096)
    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=200)
    name: str | None = Field(default=None, max_length=64)


# ---------- Preset ----------
class PresetIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = ""
    system_prompt: str = ""
    mode: Literal["standard", "aiops", "creator", "plugin", "coding"] = "standard"
    # 启用的 MCP 服务器 id；None=不限制（继承全部已启用），[]=明确不启用
    mcp_server_ids: list[str] | None = None
    # 启用的插件 id；None=不限制（继承全部已启用），[]=明确不启用
    plugin_ids: list[str] | None = None
    # 绑定的技能 id；None / [] 表示不绑定（未绑定预设不受技能影响）
    skill_ids: list[str] | None = None
    # 绑定的知识库（数据集）：仅绑定后该 Preset 的 kb_search 才能检索
    kb_dataset_id: str | None = None
    kb_dataset_name: str | None = None
    # 输出来源引用：开启时回答要求标注知识库来源（关闭则不注入标注要求、不落库来源）
    citation_enabled: bool = True

    @field_validator("skill_ids")
    @classmethod
    def _dedupe_skill_ids(cls, value: list[str] | None) -> list[str] | None:
        """技能绑定按顺序去重，避免同一技能重复注入。"""
        if value is None:
            return None
        return list(dict.fromkeys(value))


class PresetOut(PresetIn, ORMModel):
    id: str
    is_active: bool
    created_at: UtcDatetime


# ---------- 技能 ----------
class SkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = ""
    # 技能指令正文：绑定预设后注入系统提示词
    instruction: str = ""
    enabled: bool = True


class SkillOut(SkillIn, ORMModel):
    id: str
    # manual=手工创建，zip=上传技能包
    source: str = "manual"
    package_name: str | None = None
    files: list[str] | None = None
    # 开发者：创建 / 上传技能的用户名；历史数据为空
    author: str = ""
    # 绑定的 Agent（预设）数量
    bound_agent_count: int = 0
    created_at: UtcDatetime
    updated_at: UtcDatetime


# ---------- MCP 服务器 ----------
class McpServerIn(BaseModel):
    name: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    transport: Literal["stdio", "streamable-http"]
    command: str | None = None
    args: list[str] | None = None
    env: dict[str, str] | None = None
    cwd: str | None = None
    url: str | None = None
    headers: dict[str, str] | None = None
    tool_call_timeout_ms: int = 60000
    fail_on_startup_error: bool = False
    enabled: bool = True


class McpServerOut(McpServerIn, ORMModel):
    id: str
    created_at: UtcDatetime


class McpToolOut(BaseModel):
    server: str
    name: str
    full_name: str  # mcp__<serverName>__<tool>
    description: str = ""


class PlatformMcpAuthIn(BaseModel):
    """平台 MCP Server 鉴权开关：开启后必须携带个人中心创建的访问令牌。"""

    token_enabled: bool


# ---------- 插件 ----------
class PluginToolIn(BaseModel):
    """插件声明的工具：参数 schema + HTTP 请求模板（字符串中的 {arg} 由调用参数填充）。

    ``capability`` 仅供平台内置插件使用，指向进程内能力实现，优先于 request。
    """

    name: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    description: str = ""
    parameters: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})
    request: dict[str, Any] = Field(default_factory=dict)  # method/url/headers/params/body/timeout
    capability: str = ""  # 平台内置能力标识（仅 source=builtin 可用）


class PluginIn(BaseModel):
    key: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    name: str = Field(min_length=1, max_length=64)
    version: str = "1.0.0"
    author: str = ""
    description: str = ""
    kind: Literal["prompt", "tool"] = "prompt"
    system_prompt: str = ""
    tools: list[PluginToolIn] | None = None
    # 插件贡献的前端 UI 声明：routes / settingsTabs（component 仅允许本地白名单 key）
    ui: dict[str, Any] = Field(default_factory=dict)
    source: Literal["local", "upload", "cordis-market", "builtin"] = "local"
    enabled: bool = True


class PluginOut(PluginIn, ORMModel):
    id: str
    installed_at: UtcDatetime
    # 来源分类：builtin(平台内置) / market(插件市场) / local(自研或第三方)
    origin: str = "local"

    @field_validator("tools", mode="before")
    @classmethod
    def _tools_default(cls, v: Any) -> Any:
        """ORM 里 tools 可能为 None，API 层统一返回空列表。"""
        return v if v is not None else []

    @field_validator("ui", mode="before")
    @classmethod
    def _ui_default(cls, v: Any) -> Any:
        """ORM 里 ui 可能为 None（旧数据），API 层统一返回空对象。"""
        return v if v is not None else {}


class PluginTestIn(BaseModel):
    """插件自测：不填 tool 时仅返回注入内容预览。"""

    tool: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)


class PluginTestOut(BaseModel):
    ok: bool
    kind: str
    prompt_preview: str = ""
    tool_names: list[str] = Field(default_factory=list)
    result: str = ""
    latency_ms: int = 0
    error: str | None = None


class MarketInstallIn(BaseModel):
    """市场插件安装：npm 包名，支持 @scope/name 形式。"""

    name: str = Field(pattern=r"^[@A-Za-z0-9._/-]{1,120}$")
    # 兼容模式：允许平台自动授予 dsh 版本豁免（--accept-risk）后重试安装
    allow_incompatible: bool = False


class DshWebGuiStartIn(BaseModel):
    """启动官方 DSH Web GUI：端口缺省时使用配置值，占用则自动顺延。"""

    port: int | None = Field(default=None, ge=1, le=65535)
    restart: bool = False


class DshUpgradeIn(BaseModel):
    """一键升级 / 回滚：缺省处理全部组件；force 表示忽略插件兼容性风险。"""

    components: list[Literal["cli", "sdk"]] | None = None
    force: bool = False


# ---------- 会话 / 消息 ----------
class SessionIn(BaseModel):
    title: str = "新会话"
    model_config_id: str | None = None
    preset_id: str | None = None
    workspace_dir: str | None = None
    pinned: bool = False


class SessionPatch(BaseModel):
    title: str | None = None
    model_config_id: str | None = None
    preset_id: str | None = None
    workspace_dir: str | None = None
    pinned: bool | None = None
    archived: bool | None = None


class SessionOut(SessionIn, ORMModel):
    id: str
    user_id: str | None = None
    archived: bool = False
    archived_at: UtcDatetime | None = None
    created_at: UtcDatetime


class MessageOut(ORMModel):
    id: str
    session_id: str
    role: str
    content_blocks: list[dict[str, Any]]
    created_at: UtcDatetime
    # 助手回复耗时（毫秒），用户消息为空
    duration_ms: int | None = None
    # 本轮累计 token 用量，用户消息为空
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


# ---------- 聊天 ----------
class RunOut(BaseModel):
    run_id: str
    session_id: str


class RunCodeIn(BaseModel):
    """运行聊天消息里的代码块：语言取代码块标记，代码为原文。"""

    language: str = ""
    code: str = ""
    timeout: int | None = None


class AskAnswerIn(BaseModel):
    """回答 agent 的提问；answer 为空字符串表示跳过。"""

    answer: str = ""


class AskCreateIn(BaseModel):
    """MCP 桥接子进程发起提问：把卡片推送到会话当前运行的前端并等待回答。"""

    session_id: str
    question: str
    title: str = ""
    placeholder: str = ""
    suggestions: list[str] = []


class TraceEventOut(ORMModel):
    id: int
    session_id: str
    run_id: str
    seq: int
    event_type: str
    payload: dict[str, Any]
    created_at: UtcDatetime


# ---------- 定时任务 ----------
class ScheduledTaskIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    prompt: str = Field(min_length=1)
    model_config_id: str | None = None
    preset_id: str | None = None
    skill_ids: list[str] = Field(default_factory=list)
    schedule_type: Literal["daily", "interval", "once"] = "daily"
    daily_time: str = Field(default="09:00", pattern=r"^\d{2}:\d{2}$")
    interval_minutes: int = Field(default=60, ge=1, le=10080)
    run_at: UtcDatetime | None = None
    valid_until: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    enabled: bool = True


class ScheduledTaskOut(ScheduledTaskIn, ORMModel):
    id: str
    next_run_at: UtcDatetime | None = None
    last_run_at: UtcDatetime | None = None
    last_status: str = ""
    last_result: str = ""
    last_session_id: str | None = None
    created_by: str | None = None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class ScheduledTaskRunOut(BaseModel):
    task_id: str
    session_id: str
    status: str
    result: str = ""


# ---------- 记忆 ----------
class MemoryConfigOut(BaseModel):
    """记忆功能配置（全局单例，默认关闭）。"""

    enabled: bool = False
    auto_capture: bool = True
    inject_limit: int = 12
    updated_at: UtcDatetime | None = None


class MemoryConfigIn(BaseModel):
    enabled: bool | None = None
    auto_capture: bool | None = None
    inject_limit: int | None = Field(default=None, ge=1, le=50)


class MemoryItemIn(BaseModel):
    content: str = Field(min_length=1, max_length=500)
    category: Literal["preference", "fact", "instruction"] = "fact"


class MemoryItemOut(ORMModel):
    id: str
    content: str
    category: str
    source: str
    session_id: str | None = None
    hits: int = 0
    created_at: UtcDatetime


# ---------- LDAP 接入 ----------
class LdapConfigIn(BaseModel):
    enabled: bool = True
    server_url: str = Field(min_length=1, max_length=256)
    bind_dn: str = ""
    # 留空表示提交时沿用数据库中的密码
    bind_password: str = ""
    base_dn: str = ""
    user_search_base: str = ""
    user_filter: str = "(cn={username})"
    user_dn_template: str = ""
    use_starttls: bool = False
    connect_timeout: int = Field(default=5, ge=1, le=30)
    default_role_id: str | None = None
    auto_create_user: bool = True


class LdapConfigOut(BaseModel):
    enabled: bool
    server_url: str
    bind_dn: str
    bind_password: str = ""
    bind_password_set: bool = False
    base_dn: str
    user_search_base: str
    user_filter: str
    user_dn_template: str
    use_starttls: bool
    connect_timeout: int
    default_role_id: str | None = None
    auto_create_user: bool
    updated_at: UtcDatetime | None = None


class LdapTestIn(LdapConfigIn):
    """测试连接：可选用 test_username / test_password 验证真实用户登录。"""

    test_username: str = ""
    test_password: str = ""


class LdapTestOut(BaseModel):
    ok: bool
    server_ok: bool = False
    user_ok: bool | None = None
    message: str = ""
    user_dn: str = ""
    display_name: str = ""
    mail: str = ""


class OidcConfigIn(BaseModel):
    enabled: bool = False
    issuer_url: str = ""
    logout_url: str = ""
    client_id: str = ""
    # 留空表示提交时沿用数据库中的 secret
    client_secret: str = ""
    redirect_uri: str = ""
    scope: str = "openid profile email"
    username_claim: str = "preferred_username"
    display_name_claim: str = "name"
    login_button_text: str = "一键单点登录"


class OidcConfigOut(BaseModel):
    enabled: bool
    issuer_url: str
    logout_url: str
    client_id: str
    client_secret: str = ""
    client_secret_set: bool = False
    redirect_uri: str
    scope: str
    username_claim: str
    display_name_claim: str
    login_button_text: str
    updated_at: UtcDatetime | None = None


# ---------- RBAC ----------
class RoleBrief(BaseModel):
    id: str
    name: str


class RoleIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = ""
    permissions: list[str] = Field(default_factory=list)


class RoleOut(RoleIn, ORMModel):
    id: str
    is_builtin: bool
    created_at: UtcDatetime


class RbacUserIn(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    password: str = Field(min_length=1, max_length=128)
    display_name: str = Field(default="", max_length=128)
    phone: str = Field(default="", max_length=32)
    role_ids: list[str] = Field(default_factory=list)


class UserPhoneIn(BaseModel):
    """绑定 / 解绑手机号（空字符串表示解绑）。"""

    phone: str = Field(default="", max_length=32)


class UserPasswordIn(BaseModel):
    """管理员重置本地用户登录密码。"""

    password: str = Field(min_length=1, max_length=128)


class UserRolesIn(BaseModel):
    role_ids: list[str] = Field(default_factory=list)


class RbacUserOut(BaseModel):
    id: str
    username: str
    display_name: str = ""
    auth_source: str = "local"
    phone: str = ""
    roles: list[RoleBrief] = Field(default_factory=list)
    created_at: UtcDatetime


class PermissionItemOut(BaseModel):
    code: str
    label: str
    description: str = ""


# ---------- 会话归档自动维护 ----------
class ArchiveConfigIn(BaseModel):
    """归档自动维护配置（开关 + 阈值）。"""

    enabled: bool = False
    # 未活跃天数阈值：最后一条消息距今 ≥ N 天则归档；N >= 1
    inactive_days_threshold: int = Field(default=7, ge=1, le=3650)


class ArchiveConfigOut(ArchiveConfigIn, ORMModel):
    updated_at: UtcDatetime | None = None


class ArchivePreviewItem(BaseModel):
    """预览里单个会话的活跃信息。"""

    id: str
    title: str
    user_id: str | None = None
    archived: bool
    created_at: UtcDatetime
    archived_at: UtcDatetime | None = None
    last_message_at: UtcDatetime | None = None
    inactive_days: int  # 距今未活跃天数（向下取整）
    will_archive: bool  # 按当前阈值是否会被自动归档


class ArchiveRunOut(BaseModel):
    """立即执行一次自动归档的结果。"""

    checked: int  # 未归档会话总数
    archived_count: int  # 本次新归档数量
    threshold_days: int
    archived_ids: list[str] = Field(default_factory=list)


class PermissionGroupOut(BaseModel):
    module: str
    items: list[PermissionItemOut]


# ---------- 多 Agent 协作 ----------
class AgentTeamRoleIn(BaseModel):
    name: str = Field(min_length=1, max_length=32)
    role: str = Field(default="", max_length=64)
    description: str = Field(default="", max_length=256)


class AgentTeamRoleOut(AgentTeamRoleIn):
    pass


class AgentTeamConfigIn(BaseModel):
    enabled: bool = False
    trigger: Literal["command", "always"] = "command"
    max_members: int = Field(default=4, ge=2, le=8)
    max_parallel: int = Field(default=2, ge=1, le=8)
    max_tasks: int = Field(default=8, ge=1, le=20)
    planning_mode: Literal["auto", "model", "template", "fast"] = "fast"
    task_timeout_s: int = Field(default=300, ge=30, le=1800)
    # 质量门禁：验证/审查阶段失败时团队门禁结论为 fail
    quality_gate: bool = True
    member_model_config_id: str | None = None
    roles: list[AgentTeamRoleIn] = Field(default_factory=list)


class AgentTeamConfigOut(AgentTeamConfigIn):
    updated_at: UtcDatetime | None = None
    # 内置插件 dsh-agent-teams 的启用状态：未启用时设置页只读
    plugin_enabled: bool = True


class AgentTeamPlanPreviewIn(BaseModel):
    goal: str = Field(min_length=1, max_length=2000)
    use_model: bool = True


class AgentTeamPlanOut(BaseModel):
    team_name: str
    members: list[dict[str, Any]] = Field(default_factory=list)
    tasks: list[dict[str, Any]] = Field(default_factory=list)
    source: str = "template"
    warning: str = ""


class AgentTeamLatestOut(BaseModel):
    team: dict[str, Any] | None = None


class AgentTeamSummaryOut(BaseModel):
    """团队看板列表项：只带统计与元信息，明细走详情接口。"""

    team_id: str
    session_id: str
    run_id: str
    session_title: str = ""
    team_name: str = "协作团队"
    goal: str = ""
    status: str = "running"
    phase: str = ""
    plan_source: str = ""
    member_count: int = 0
    task_total: int = 0
    task_completed: int = 0
    task_failed: int = 0
    task_active: int = 0
    started_at: int = 0
    ended_at: int | None = None
    duration_ms: int | None = None
    updated_at: UtcDatetime | None = None


class AgentTeamListOut(BaseModel):
    teams: list[AgentTeamSummaryOut] = Field(default_factory=list)
    total: int = 0


class AgentTeamMemberTranscriptItemOut(BaseModel):
    """成员会话回放条目：一段推理/正文、一次工具调用或一条错误。"""

    kind: str = "content"  # content | reasoning | tool | error
    text: str = ""
    tool: str = ""
    phase: str = ""
    content: str = ""
    is_error: bool = False


class AgentTeamMemberTranscriptOut(BaseModel):
    """单个成员在一次团队运行中的完整会话回放。"""

    team_id: str
    team_name: str = "协作团队"
    goal: str = ""
    member: str
    role: str = ""
    status: str = ""
    model: str = ""
    task_id: str | None = None
    task_subject: str = ""
    prompt: str = ""
    output: str = ""
    items: list[AgentTeamMemberTranscriptItemOut] = Field(default_factory=list)
    truncated: bool = False
    started_at: int | None = None


# ---------- 知识库对接 ----------
class KnowledgeBaseConfigIn(BaseModel):
    enabled: bool = False
    provider: str = "auto"
    base_url: str = Field(default="", max_length=512)
    api_key: str = Field(default="", max_length=512)
    dataset_id: str = Field(default="", max_length=128)
    dataset_name: str = Field(default="", max_length=256)
    top_k: int = Field(default=5, ge=1, le=20)
    score_threshold: float = Field(default=0.0, ge=0.0, le=1.0)
    timeout_s: int = Field(default=20, ge=5, le=120)

    @field_validator("provider")
    @classmethod
    def _check_provider(cls, value: str) -> str:
        value = (value or "auto").strip().lower()
        if value not in ("auto", "ragflow", "dify", "weknora"):
            raise ValueError("provider 仅支持 auto / ragflow / dify / weknora")
        return value


class KnowledgeBaseConfigOut(KnowledgeBaseConfigIn):
    """api_key 统一返回掩码；has_api_key 表示是否已保存密钥。"""

    api_key: str = ""
    has_api_key: bool = False
    updated_at: UtcDatetime | None = None


class ThirdPartyKbIn(BaseModel):
    """新增/编辑一条第三方知识库连接。"""

    name: str = Field(default="", max_length=128)
    enabled: bool = True
    provider: str = "auto"
    base_url: str = Field(default="", max_length=512)
    api_key: str = Field(default="", max_length=512)
    dataset_id: str = Field(default="", max_length=128)
    dataset_name: str = Field(default="", max_length=256)
    top_k: int = Field(default=5, ge=1, le=20)
    score_threshold: float = Field(default=0.0, ge=0.0, le=1.0)
    timeout_s: int = Field(default=20, ge=5, le=120)

    @field_validator("provider")
    @classmethod
    def _check_provider(cls, value: str) -> str:
        value = (value or "auto").strip().lower()
        if value not in ("auto", "ragflow", "dify", "weknora"):
            raise ValueError("provider 仅支持 auto / ragflow / dify / weknora")
        return value


class ThirdPartyKbOut(ThirdPartyKbIn):
    """第三方知识库连接（api_key 返回掩码）。"""

    id: str
    provider_label: str = ""
    api_key: str = ""
    has_api_key: bool = False
    created_at: UtcDatetime | None = None
    updated_at: UtcDatetime | None = None


class KnowledgeBaseConnectionIn(BaseModel):
    """未保存配置时的临时连接参数（拉取知识库 / 测试连接）。

    provider 为 auto 时由服务端依次探测 RAGFlow / Dify / WeKnora，
    因此第三方只需填写服务地址与 API Key 即可拉取知识库。
    """

    provider: str = "auto"
    base_url: str = Field(default="", max_length=512)
    api_key: str = Field(default="", max_length=512)
    timeout_s: int = Field(default=20, ge=5, le=120)

    @field_validator("provider")
    @classmethod
    def _check_provider(cls, value: str) -> str:
        value = (value or "auto").strip().lower()
        if value not in ("auto", "ragflow", "dify", "weknora"):
            raise ValueError("provider 仅支持 auto / ragflow / dify / weknora")
        return value


class KnowledgeBaseTestIn(KnowledgeBaseConnectionIn):
    dataset_id: str = Field(default="", max_length=128)
    top_k: int = Field(default=5, ge=1, le=20)
    score_threshold: float = Field(default=0.0, ge=0.0, le=1.0)
    question: str = Field(default="", max_length=500)


class KnowledgeBaseDatasetOut(BaseModel):
    id: str
    name: str
    document_count: int = 0
    chunk_count: int = 0
    description: str = ""


class KnowledgeBaseDatasetListOut(BaseModel):
    datasets: list[KnowledgeBaseDatasetOut] = Field(default_factory=list)
    total: int = 0
    # provider=auto 时返回实际识别到的服务商，便于前端回填保存
    provider: str = ""
    provider_label: str = ""


class KnowledgeBaseHitOut(BaseModel):
    content: str
    score: float | None = None
    source: str = ""
    dataset: str = ""


class KnowledgeBaseTestOut(BaseModel):
    ok: bool = True
    provider: str = "ragflow"
    provider_label: str = ""
    latency_ms: int = 0
    datasets: list[KnowledgeBaseDatasetOut] = Field(default_factory=list)
    dataset_count: int = 0
    dataset_id: str = ""
    dataset_name: str = ""
    sample_question: str = ""
    hits: list[KnowledgeBaseHitOut] = Field(default_factory=list)
    warning: str = ""


class KnowledgeBaseProviderOut(BaseModel):
    provider: str
    label: str
    description: str
    base_url_hint: str
    api_key_hint: str
    dataset_label: str


# ---------- 平台自有知识库 ----------
class OwnKnowledgeParserRule(BaseModel):
    """按文件类型配置的解析引擎路由规则。"""

    file_types: list[str] = Field(default_factory=list)
    engine: Literal["builtin", "deep"] = "builtin"


class OwnKnowledgeBaseIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=512)
    enabled: bool = True
    # document(文档类型) | qa(问答类型)
    kb_type: Literal["document", "qa"] = "document"
    # 向量化使用的嵌入模型；留空表示不启用向量检索（仅关键词）
    embedding_model_id: str = Field(default="", max_length=32)
    # 分块设置与解析引擎（知识库默认值，上传时可覆盖）
    chunk_size: int = Field(default=600, ge=100, le=4000)
    chunk_overlap: int = Field(default=80, ge=0, le=1000)
    chunk_strategy: Literal["auto", "fixed"] = "auto"
    separators: list[str] = Field(default_factory=list)
    parser_engine: Literal["auto", "builtin", "deep"] = "auto"
    # 按文件类型的解析引擎规则；未配置的文件类型使用内置解析引擎
    parser_engine_rules: list[OwnKnowledgeParserRule] = Field(default_factory=list)
    # 多模态图像处理：开启后文档内图片与直接上传的图片由视觉模型生成描述入库
    enable_multimodal: bool = False
    vlm_model_id: str = Field(default="", max_length=32)


class OwnKnowledgeBaseOut(BaseModel):
    id: str
    name: str
    description: str = ""
    enabled: bool = True
    kb_type: str = "document"
    kb_type_label: str = "文档类型"
    embedding_model_id: str = ""
    embedding_model: str = ""
    # 是否已具备向量检索条件（有嵌入模型且向量库可用）
    has_vector: bool = False
    chunk_size: int = 600
    chunk_overlap: int = 80
    chunk_strategy: str = "auto"
    separators: list[str] = Field(default_factory=list)
    parser_engine: str = "builtin"
    parser_engine_rules: list[OwnKnowledgeParserRule] = Field(default_factory=list)
    enable_multimodal: bool = False
    vlm_model_id: str = ""
    vlm_model: str = ""
    created_by: str = ""
    document_count: int = 0
    chunk_count: int = 0
    qa_count: int = 0
    created_at: UtcDatetime | None = None
    updated_at: UtcDatetime | None = None


class OwnKnowledgeBaseListOut(BaseModel):
    knowledge_bases: list[OwnKnowledgeBaseOut] = Field(default_factory=list)
    total: int = 0


class OwnKnowledgeDocumentOut(BaseModel):
    id: str
    kb_id: str
    title: str = ""
    filename: str = ""
    content_type: str = ""
    size_bytes: int = 0
    char_count: int = 0
    chunk_count: int = 0
    status: str = "ready"
    error: str = ""
    # indexed | skipped(未配置嵌入模型/向量库) | failed
    vector_status: str = ""
    vector_error: str = ""
    # 入库时实际使用的分块与解析设置
    chunk_size: int = 600
    chunk_overlap: int = 80
    chunk_strategy: str = "auto"
    separators: list[str] = Field(default_factory=list)
    parser_engine: str = "auto"
    # 多模态图像处理命中的图片数量
    image_count: int = 0
    # 原文是否可用于重建知识（网页文档恒为 True，可重新抓取）
    has_file: bool = False
    created_by: str = ""
    created_at: UtcDatetime | None = None

    @field_validator("separators", mode="before")
    @classmethod
    def _default_separators(cls, value: object) -> list[str]:
        # 存量文档列迁移后可能为 NULL，统一回落为空列表（表示使用系统默认分隔符）
        return list(value or [])

    @field_validator("chunk_size", "chunk_overlap", mode="before")
    @classmethod
    def _default_chunk_number(cls, value: object, info: ValidationInfo) -> int:
        if value is None:
            return 600 if info.field_name == "chunk_size" else 80
        return int(value)

    @field_validator("chunk_strategy", "parser_engine", mode="before")
    @classmethod
    def _default_chunk_text(cls, value: object) -> str:
        return str(value) if value else "auto"


class OwnKnowledgeDocumentListOut(BaseModel):
    documents: list[OwnKnowledgeDocumentOut] = Field(default_factory=list)
    total: int = 0


class OwnKnowledgeChunkOut(BaseModel):
    id: str
    doc_id: str
    ordinal: int = 0
    content: str = ""


class OwnKnowledgeChunkListOut(BaseModel):
    doc_id: str
    chunks: list[OwnKnowledgeChunkOut] = Field(default_factory=list)
    total: int = 0


class OwnKnowledgeWebpageIn(BaseModel):
    """网页导入请求：抓取正文后按分块设置切片入库（留空沿用知识库默认值）。"""

    url: str = Field(min_length=1, max_length=2048)
    title: str = Field(default="", max_length=256)
    chunk_size: int | None = None
    chunk_overlap: int | None = None
    chunk_strategy: str = ""
    separators: list[str] = Field(default_factory=list)
    parser_engine: str = ""


class OwnKnowledgeReparseIn(BaseModel):
    """重建知识请求：按新配置重新解析原文并重建切片与向量（留空沿用知识库默认值）。"""

    chunk_size: int | None = None
    chunk_overlap: int | None = None
    chunk_strategy: str = ""
    separators: list[str] = Field(default_factory=list)
    parser_engine: str = ""


class OwnKnowledgeSearchIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    kb_ids: list[str] = Field(default_factory=list)
    top_k: int = Field(default=5, ge=1, le=20)


class OwnKnowledgeHitOut(BaseModel):
    chunk_id: str
    kb_id: str
    doc_id: str
    doc_title: str = ""
    filename: str = ""
    ordinal: int = 0
    content: str = ""
    # 问答类型知识库命中时的问题原文
    question: str = ""
    kb_type: str = "document"
    score: float = 0.0
    raw_score: float = 0.0
    # vector | keyword
    retrieval: str = "keyword"
    matched_terms: list[str] = Field(default_factory=list)


class OwnKnowledgeSearchOut(BaseModel):
    question: str = ""
    hits: list[OwnKnowledgeHitOut] = Field(default_factory=list)
    scanned: int = 0
    elapsed_ms: int = 0
    # vector（全部向量检索）| keyword（全部关键词）| hybrid（混合）
    mode: str = "keyword"
    knowledge_bases: list[dict] = Field(default_factory=list)


class OwnKnowledgeKbTypeOut(BaseModel):
    value: str
    label: str
    description: str


# ---------- 联网搜索 ----------
class WebSearchConfigIn(BaseModel):
    enabled: bool = False
    provider: str = Field(default="bing_rss", max_length=32)
    api_key: str = Field(default="", max_length=512)
    base_url: str = Field(default="", max_length=512)
    proxy_url: str = Field(default="", max_length=512)
    max_results: int = Field(default=5, ge=1, le=10)
    include_date: bool = False
    timeout_s: int = Field(default=20, ge=3, le=120)
    blacklist: list[str] = Field(default_factory=list)


class WebSearchConfigOut(WebSearchConfigIn):
    """api_key 统一返回掩码；has_api_key 表示是否已保存密钥。"""

    api_key: str = ""
    has_api_key: bool = False
    provider_label: str = ""
    configured: bool = False
    updated_at: UtcDatetime | None = None


class WebSearchProviderOut(BaseModel):
    provider: str
    label: str
    free: bool = False
    requires_api_key: bool = False
    requires_base_url: bool = False
    api_url: str = ""
    description: str = ""


class WebSearchTestIn(BaseModel):
    # 未保存时直接使用表单参数测试；api_key/q 留空或为掩码时沿用已保存值
    provider: str = Field(default="bing_rss", max_length=32)
    api_key: str = Field(default="", max_length=512)
    base_url: str = Field(default="", max_length=512)
    proxy_url: str = Field(default="", max_length=512)
    timeout_s: int = Field(default=20, ge=3, le=120)
    max_results: int = Field(default=3, ge=1, le=10)
    query: str = Field(default="", max_length=200)


class WebSearchResultOut(BaseModel):
    title: str = ""
    url: str = ""
    snippet: str = ""
    source: str = ""
    published_at: str = ""


class WebSearchTestOut(BaseModel):
    ok: bool = True
    provider: str = ""
    provider_label: str = ""
    query: str = ""
    latency_ms: int = 0
    total: int = 0
    results: list[WebSearchResultOut] = Field(default_factory=list)
    warning: str = ""


class WebSearchStatusOut(BaseModel):
    """聊天输入框「联网搜索」开关的可用状态。"""

    enabled: bool = False
    # 是否具备开启条件（内置搜索可用，或平台搜索引擎已配置）
    available: bool = False
    # 联网搜索插件当前是否启用（与对话开关双向同步）
    plugin_enabled: bool = False
    # 当前用户是否有插件管理权限（无权限时开关只读）
    can_control: bool = False
    provider: str = ""
    provider_label: str = ""
    configured: bool = False
    max_results: int = 5


class WebSearchStateIn(BaseModel):
    """对话开关 → 联网搜索插件启停。"""

    enabled: bool


class OwnKnowledgeOptionOut(BaseModel):
    """前端下拉/说明用的枚举项：解析引擎、分块策略等。"""

    value: str
    label: str
    description: str = ""
    # 解析引擎支持的扩展名（不含点），用于按文件类型过滤可选项
    file_types: list[str] = Field(default_factory=list)


class OwnKnowledgeVectorOut(BaseModel):
    enabled: bool = False
    ok: bool = False
    url: str = ""
    grpc: str = ""
    message: str = ""


class OwnKnowledgeEmbeddingModelOut(BaseModel):
    id: str
    name: str
    provider: str = ""
    model: str = ""
    is_default: bool = False


class OwnKnowledgeVisionModelOut(BaseModel):
    """可选视觉模型（用于多模态图像描述）。"""

    id: str
    name: str
    provider: str = ""
    model: str = ""
    is_default: bool = False


class OwnKnowledgeMetaOut(BaseModel):
    extensions: list[str] = Field(default_factory=list)
    image_extensions: list[str] = Field(default_factory=list)
    max_size_mb: int = 10
    max_images: int = 20
    chunk_size: int = 600
    chunk_overlap: int = 80
    chunk_strategy: str = "auto"
    separators: list[str] = Field(default_factory=list)
    parser_engine: str = "builtin"
    parser_engine_default: str = "builtin"
    kb_types: list[OwnKnowledgeKbTypeOut] = Field(default_factory=list)
    chunk_strategies: list[OwnKnowledgeOptionOut] = Field(default_factory=list)
    parser_engines: list[OwnKnowledgeOptionOut] = Field(default_factory=list)
    embedding_models: list[OwnKnowledgeEmbeddingModelOut] = Field(default_factory=list)
    vision_models: list[OwnKnowledgeVisionModelOut] = Field(default_factory=list)
    vector: OwnKnowledgeVectorOut = Field(default_factory=OwnKnowledgeVectorOut)


# ---------- 问答类知识库 ----------
class OwnKnowledgeQaIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    answer: str = Field(min_length=1, max_length=4000)


class OwnKnowledgeQaOut(BaseModel):
    id: str
    kb_id: str
    question: str
    answer: str
    created_by: str = ""
    created_at: UtcDatetime | None = None
    updated_at: UtcDatetime | None = None


class OwnKnowledgeQaListOut(BaseModel):
    qa_pairs: list[OwnKnowledgeQaOut] = Field(default_factory=list)
    total: int = 0


# ---------- 个人访问令牌 ----------
class UserTokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    # 令牌权限范围：必须是用户自身已拥有的模块级权限，空表示非法
    permissions: list[str] = Field(default_factory=list)
    # 有效期（天），0 表示长期有效
    expires_in_days: int = Field(default=0, ge=0, le=3650)


class UserTokenOut(ORMModel):
    id: str
    name: str
    token_prefix: str
    permissions: list[str]
    enabled: bool
    expires_at: UtcDatetime | None = None
    last_used_at: UtcDatetime | None = None
    created_at: UtcDatetime | None = None


class UserTokenCreatedOut(BaseModel):
    """创建令牌响应：明文只在这一次返回。"""

    token: str
    item: UserTokenOut
