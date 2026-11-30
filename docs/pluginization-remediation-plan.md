# 「一切皆插件」整改清单

> 范围：`backend/app`（FastAPI）、`frontend/src`（Vue3）、运行时集成（dsh SDK/CLI）、工程基建。
> 基线：2026-11-23 代码审计结论——插件框架成立，但平台能力、搜索 provider、IM 渠道、模型接入、Skills、前端页面仍是独立写死子系统；工程规范缺少 lint / 类型检查 / CI / 版本控制。

## 0. 完成定义（Definition of Done）

满足以下全部条件才算真正落地「一切皆插件」：

1. **新增一种能力只增文件、不改核心分发代码**：新增搜索引警、IM 渠道、平台能力、内置工具组时，只需新增一个模块并注册，`web_search.py` / `tool_registry.py` / `platform_capabilities.py` 等核心文件不再出现新的 `if/elif` 或静态字典分支。
2. **所有能力可在插件管理页看到并启停**：内置能力与第三方插件使用同一张 `plugins` 表、同一套 Preset 绑定、同一套权限校验。
3. **前端可由插件贡献入口**：插件清单可声明菜单/路由/设置页，前端按清单动态挂载，无需改 `router/index.ts`。
4. **规范门禁可自动执行**：`ruff + mypy + eslint + prettier + vitest + pytest` 全部进入 CI，任何提交不通过即失败。
5. **单一事实来源**：每种能力只有一个注册表；不存在 schema 枚举、前端选项、后端分发三处各写一份 provider 列表。

## 1. 目标架构

### 1.1 统一能力模型

新增 `backend/app/core/capabilities/` 包，定义能力规格与注册中心：

```python
# app/core/capabilities/types.py
@dataclass(frozen=True)
class CapabilitySpec:
    id: str                    # 全局唯一：platform.info / tool.fs / search.bing_rss / im.feishu / model.dashscope
    kind: str                  # platform | tool | search | im | model | ui
    title: str
    provider: Callable[..., Any]   # handler 或工厂
    plugin_key: str            # 归属插件（内置能力也有归属插件）
    config_schema: dict = field(default_factory=dict)
    requires_permission: str | None = None
    metadata: dict = field(default_factory=dict)  # label/icon/ui 等
```

```python
# app/core/capabilities/registry.py
def register(spec: CapabilitySpec) -> None: ...
def get(capability_id: str) -> CapabilitySpec: ...
def iter_kind(kind: str) -> Iterator[CapabilitySpec]: ...
def discover(package: str = "app.core.capabilities.providers") -> None:
    """pkgutil 遍历子模块并 import，触发模块内 @capability 注册。"""
```

```python
# 模块内注册写法（唯一允许的扩展方式）
@capability("search.bing_rss", kind="search", title="Bing 网页搜索（免 Key）", plugin_key="dsh-web-search")
class BingRssProvider: ...
```

### 1.2 能力与插件的装配链路

```
Preset.plugin_ids
  → allowed_plugins()（已有）
  → 插件声明 capabilities[] / tools[].capability
  → capabilities.registry 解析出 CapabilitySpec
  → 运行时装配：tools / prompt / UI manifest
```

装配入口收敛到一处：

- 后端：`build_runtime_context()` 中统一调用 `capabilities.build_runtime_bundle(preset_plugins)`，返回 `{tools, prompt, ui}`。
- 工具规格：`local_runtime` 与 `mcp_bridge` 不再直接调用 `all_builtin_specs()`，改为消费 bundle。
- 前端：`GET /api/plugins/ui-manifest` 返回启用插件的 UI 声明，前端动态注册。

### 1.3 目录规划（目标态）

```
backend/app/core/
  capabilities/
    registry.py            # 注册中心 + discover
    types.py               # CapabilitySpec / 协议
    providers/
      platform_info.py     # @capability("platform.info")
      platform_config.py
      platform_ops.py
      tool_fs.py           # @capability("tool.fs", ...)
      tool_shell.py
      tool_office.py
      tool_ssh.py
      search_bing_rss.py
      search_tavily.py
      im_feishu.py
      im_wecom.py
      model_dashscope.py
  web_search.py            # 只保留编排：search()/策略/结果归一化
  tool_registry.py         # 只保留注册表基础设施与兼容层
  platform_capabilities.py # 兼容期 re-export，随后删除

frontend/src/
  plugins/
    registry.ts            # 本地组件白名单映射
    routes.ts              # 动态路由注入
    menu.ts                # 菜单合并
```

## 2. 阶段 0：工程基线（P0，先做）

| 步骤 | 具体动作 | 验收 |
|---|---|---|
| 0.1 版本控制 | `git init`；新增 `.gitignore`：`data/`、`dist/`、`node_modules/`、`.pytest_cache/`、`__pycache__/`、`*.log`、`.venv/`、`reports/`、`notes/`、`attachments/`、`.screenshots/`；把 `赛车游戏/`、`snake/`、`search_baidu.html`、`debug.log`、`readonly-e2e-probe.txt` 移出仓库或删除 | `git status` 无运行产物；`git ls-files | Select-String "data/"` 为空 |
| 0.2 后端规范工具 | 新增 `backend/pyproject.toml`：`[tool.ruff] line-length=100`、`select=[E,F,I,UP,B,BLE]`、`[tool.ruff.format]`、`[tool.mypy] python_version="3.11" ignore_missing_imports=true`（首期只检查 `app/core`） | `ruff check app`、`ruff format --check`、`mypy app/core` 可运行 |
| 0.3 前端规范工具 | 新增 `eslint.config.js`（flat config：vue + ts + import）、`.prettierrc`、`.editorconfig`；`package.json` 增加 `lint` / `format` / `typecheck` 脚本 | `npm run lint`、`npm run typecheck` 可运行 |
| 0.4 提交门禁 | 引入 `pre-commit`（后端 ruff/format，前端 lint-staged）；新增 CI 工作流执行 0.2/0.3 + `pytest` | 故意提交一个未格式化文件，CI 失败 |
| 0.5 架构文档 | 新增 `docs/plugin-architecture.md`，写明本文 1.1~1.3 的契约与「新增能力只增文件」硬约束 | 文档评审通过 |

## 3. 阶段 1：后端能力统一（P1）

### 3.1 注册中心落地

1. 新建 `app/core/capabilities/{types,registry,__init__}.py`，实现 `register/get/iter_kind/discover`。
2. 在 `app/main.py` 启动时调用 `capabilities.discover()`（幂等）。
3. 增加契约测试 `backend/tests/test_capability_registry.py`：重复 id 报错、kind 过滤、discover 幂等、未知 id 报错。
4. 增加快照测试：同一 Preset 下，旧装配结果（tools/prompt）与新 bundle 完全一致。

**验收**：注册中心测试通过；`discover()` 可自动导入 providers 目录下所有模块。

### 3.2 平台能力迁移（`platform_capabilities.py` → providers）

1. 盘点 `CAPABILITIES`（当前 1361 行文件内静态字典）中的全部能力 id，按域拆分：
   - `platform_info.py`（平台信息/模型/预设查询）
   - `platform_config.py`（配置只读）
   - `platform_ops.py`（运维诊断/用量）
   - `platform_kb.py`（知识库检索）
2. 每个能力用 `@capability("<id>", kind="platform", plugin_key="<内置插件key>")` 装饰 handler，原函数体整体搬迁。
3. `dispatch()` 改为 `registry.get(name).provider(args)`；兼容期保留旧字典回退开关 `AIOPS_CAPABILITY_COMPAT=1`。
4. 内置插件 `builtin_plugins.py` 中的 tools 声明保持不变（仍通过 `capability` 引用），验证无需改动。
5. 删除静态 `CAPABILITIES` 字典与 1361 行聚合文件。

**验收**：
- `platform_capabilities.py` 行数 < 100（仅兼容转发）。
- 删除某个 provider 模块后，对应工具从 `/api` 能力目录消失，其余不受影响。
- 现有 MCP Server 工具测试、插件测试全部通过。

### 3.3 内置工具组插件化（fs/office/ssh/shell/ask_user）

1. 在 `tool_registry.py` 中为 `BuiltinToolGroup` 增加 `plugin_key` 与 `capability_prefix` 字段。
2. 每个工具组拆为 `providers/tool_*.py`，模块内注册：
   ```python
   @capability("tool.fs", kind="tool", plugin_key="dsh-fs-tools", title="文件工具")
   def register_fs() -> BuiltinToolGroup: ...
   ```
3. `builtin_plugins.py` 新增 5 条内置插件记录（`dsh-fs-tools`、`dsh-office-tools`、`dsh-ssh-tools`、`dsh-shell-tools`、`dsh-ask-user`），声明其工具；`seed_builtin_plugins()` 幂等写入。
4. 运行时装配改为「按 Preset 启用的插件 → 收集 capability → 生成工具规格」：
   - 兼容期：`AIOPS_TOOL_PLUGIN_GATE=off|dual|on`，`dual` 时与 `all_builtin_specs()` 结果做快照比对并记录差异。
   - 切换 `on` 后，`local_runtime.py:427` 与 `mcp_bridge.py:55` 不再直接合并全量内置工具。
5. 权限预设（readonly/workspace/full）保持由 `access_deny_reason` 统一校验，不随插件化改变。

**验收**：
- 在插件管理停用 `dsh-shell-tools` 后，Agent 运行的工具列表不再出现 `shell__exec`；重新启用后恢复。
- 旧 Preset（未显式选择内置工具插件）在兼容模式下行为不变；正式切换后由迁移脚本把 5 个插件写入所有既有 Preset 的 `plugin_ids`。

### 3.4 搜索 provider 插件化

1. 定义 `SearchProvider` 协议（`id/label/free/requires_api_key/requires_base_url/check/search`）放到 `capabilities/types.py`。
2. 将 `web_search.py` 中 8 个 `_search_*` 函数逐个迁移到 `providers/search_*.py`，用 `@capability("search.<id>", kind="search", plugin_key="dsh-web-search")` 注册。
3. `web_search.py` 只保留：`PROVIDERS` 视图（由 registry 生成）、`search()` 编排、黑名单/去重/截断、`_apply_policy`。
4. `check_config()` 改为调用 provider 自身的 `check()`；`/api/web-search/providers` 从 registry 输出，字段保持不变（前端无感）。
5. CI 增加 grep 门禁：`feishu|wecom|dingtalk|bing_rss|duckduckgo` 等 provider 名不得出现在 `web_search.py` / `im_notify.py` 的主体逻辑中（仅允许出现在 providers 目录与测试）。

**验收**：
- 新增一个 `search_example.py` 后，`/api/web-search/providers` 自动出现新引擎，`web_search.py` 零改动。
- 现有 `test_web_search.py` 全绿；配置校验错误文案保持兼容。

### 3.5 模型 provider 适配器

1. 新增 `providers/model_*.py`，声明 `id/label/default_base_url/api_style/probe`，覆盖现有自定义/DeepSeek/DashScope 等。
2. `ModelConfig.provider` 校验从代码枚举改为 registry 校验；模型探测（`model_probe`）走 adapter。
3. Auto 路由规则（visual/strong/fast/default）从 `dsh_runtime`/`auto` 逻辑抽为可配置规则表（DB JSON 或 `providers/model_routing.py`），行为与现网一致并用快照测试锁定。

**验收**：现有模型配置、探测、自动路由测试全部通过；新增 provider 不改核心路由代码。

### 3.7 Skills 归一（P2，建议方案 A）

现状：`Skill` 是与 `Plugin` 平行的表，`Preset.skill_ids` 与 `plugin_ids` 两套绑定，违背单一能力模型。

**方案 A（推荐）**：
1. `Plugin.kind` 增加 `skill`；给 `Plugin` 增加通用 `manifest` JSON 列（用 `database.py` 的 `_ensure_column` 幂等迁移）。
2. 迁移脚本：`skills` → `plugins`（`instruction` → `system_prompt`；`package_name/files` → `manifest`；`source`：manual→local，zip→upload）。
3. `Preset` 合并 `skill_ids` 到 `plugin_ids`（保留旧列一个版本，读取时并集）。
4. 技能 API/前端页面改为读写 `plugins?kind=skill`。

**方案 B（低风险备选）**：保留 `Skill` 表，但通过 `@capability("skill.<id>", kind="skill")` 注册到统一能力目录，Preset 仍用 `skill_ids`，文档标注为「插件的特殊子类」。

**验收**：既有技能在对话中注入内容与顺序不变（快照测试）；前端技能管理可用；`plugin_ids` 单一入口生效。

## 4. 阶段 2：前端插件化（P1）

### 4.1 插件清单扩展

`Plugin` 增加 `ui` JSON 列（`_ensure_column` 迁移），清单结构：

```json
{
  "routes": [
    {"path": "/plugins/demo", "name": "plugin-demo", "title": "演示插件", "icon": "Grid", "component": "demo/DemoView"}
  ],
  "settingsTabs": [
    {"key": "demo", "title": "演示设置", "component": "demo/DemoSettings"}
  ]
}
```

约束：
- `component` 只能是前端本地组件白名单的 key，**禁止远程代码/任意路径**，防止供应链风险。
- UI 声明随插件 `enabled` 与 Preset 生效；无权限用户不下发。

### 4.2 后端聚合接口

1. 新增 `GET /api/plugins/ui-manifest`：返回当前用户可用（启用 + Preset 允许 + 权限过滤）的 UI 声明。
2. 内置页面（对话/历史/轨迹等）保持不变，作为「核心 UI」；只有插件贡献的入口走动态注册。

### 4.3 前端动态注册

1. `frontend/src/plugins/registry.ts`：本地组件映射表（key → `defineAsyncComponent`）。
2. `frontend/src/plugins/routes.ts`：登录后拉取 manifest，`router.addRoute()` 注入；组件缺失时告警并跳过。
3. 菜单由 `router.getRoutes()` 的 `meta` 生成（现有 `AppLayout` 改造），设置页 tabs 从 manifest 合并。
4. 卸载/停用插件后无需刷新页面即可移除路由（`router.removeRoute`）。

**验收**：
- 安装一个声明 UI 的示例插件 → 刷新后菜单出现新页面；停用后菜单消失。
- 未在白名单的 component 被拒绝并记录审计日志。
- 现有页面路由与菜单顺序不变。

## 5. 阶段 3：文件治理与代码质量（P2）

### 5.1 拆分清单（超过 800 行）

| 文件 | 行数 | 拆分方案 |
|---|---|---|
| `backend/app/core/platform_capabilities.py` | 1361 | 按 3.2 拆到 `providers/platform_*.py`，文件保留 <100 行兼容转发 |
| `backend/app/core/local_runtime.py` | 1093 | `local_runtime/run.py`（主循环）、`tools.py`（工具分发）、`stream.py`（事件/SSE）、`multimodal.py` |
| `backend/app/core/own_kb.py` | 1024 | `own_kb/service.py`、`retrieval.py`、`parsing.py`、`store.py` |
| `backend/app/api/kb.py` | 990 | API 只做参数/权限/响应；SQL 与业务下沉 `core/kb_service.py` |
| `backend/app/core/agent_team.py` | 974 | `agent_team/orchestrator.py`、`scheduler.py`、`board.py` |
| `backend/app/schemas.py` | 971 | 改为 `app/schemas/` 包，按域拆分，`__init__` 统一 re-export 保持导入兼容 |
| `frontend/src/views/settings/components/OwnKbPanel.vue` | 3131 | `panels/kb/*.vue` + `composables/useOwnKb*.ts` |
| `frontend/src/views/chat/components/MessageList.vue` | 2847 | `components/message/*.vue`（文本/推理/工具/图片/引用） |
| `frontend/src/views/plugins/PluginsView.vue` | 1831 | `components/plugin/{List,Detail,Editor,Market}.vue` |
| `frontend/src/views/chat/ChatView.vue` | 1350 | 会话状态抽 `composables/useChatSession.ts`，视图只做编排 |

**验收**：CI 增加文件行数检查，新增文件 >800 行告警、>1200 行失败。

### 5.2 异常处理规范

1. 禁止裸 `except Exception:`（当前 54 处）；必须捕获具体异常类型。
2. 顶层兜底允许 `except Exception as exc:`，但必须 `logger.exception(...)` 并转换为用户可读错误。
3. 静默 `pass`（当前 5 处）全部补日志或删除。
4. ruff 开启 `BLE001`，首期 warning，清理完成后改为 error。

**验收**：`ruff check` 无 BLE001；grep `except\s+Exception\s*:\s*$` 仅剩带日志的顶层兜底。

### 5.3 分层与重复治理

1. API 层规则：只做鉴权、参数校验、调用 core、响应封装；`db.query` 仅允许简单存在性校验。
2. 将 `api/kb.py` 的查询下沉到 `core/kb_service.py`，目标 API 层查询数 ≤3。
3. 抽取重复工具函数：shell 选择、URL 校验、权限判断、分页参数解析，统一到 `core/utils/`。
4. 前端请求统一走 `api/request.ts`；禁止组件内直接 `axios`。

**验收**：分层抽查（kb/rbac/presets）符合规则；重复函数合并后测试通过。

### 5.4 测试补齐

1. 后端：每个 capability provider 增加契约测试；注册表快照；插件停用/启用对工具列表的影响测试。
2. 前端：vitest 补齐 `ChatInput`（联网开关/权限预设）、`MessageList`（工具卡片渲染）、插件管理（安装/停用）三个关键用例。
3. 增加 E2E 冒烟脚本（现有 E2E 思路）：登录 → 建会话 → Agent 运行 → 工具调用 → 插件启停生效。

**验收**：`pytest`、`vitest run`、E2E 冒烟全部进入 CI。

## 6. 执行顺序与依赖

```
阶段 0（Git / lint / CI）
  ↓
3.1 注册中心 ──→ 3.2 平台能力 ──→ 3.3 内置工具
  │                    │
  ├──→ 3.4 搜索 provider ──→ 3.5 IM 渠道
  │
  ├──→ 3.6 模型 provider
  │
  └──→ 4.x 前端插件化（依赖插件清单 ui 字段）
                              ↓
                     3.7 Skills 归一（可并行，最后切换）
                              ↓
                     5.x 文件治理与测试补齐（贯穿各阶段）
```

原则：**每一步都保持可运行、可回滚**；同类迁移先做「双读兼容 + 快照比对」，再切主路径，最后删旧代码。

## 7. 风险与回滚

| 风险 | 影响 | 缓解 |
|---|---|---|
| 工具装配顺序变化导致模型行为变化 | 高 | `AIOPS_TOOL_PLUGIN_GATE=dual` 快照比对；差异需人工确认后切换 |
| Preset 未绑定新增内置插件导致工具消失 | 高 | 迁移脚本把 5 个内置工具插件写入所有既有 Preset；启动时自检缺失并告警 |
| 数据库加列失败（SQLite/MySQL） | 中 | 复用 `database.py` 的 `_ensure_column` 幂等迁移；升级前备份 `data/aiops.db` |
| 前端动态路由加载失败 | 中 | 组件白名单 + 失败跳过 + 审计日志；核心页面保持静态 |
| Skills 迁移丢数据 | 高 | 双写一版：旧表只读、新表写入；比对数量与注入内容后再删旧表 |
| dsh 运行时补丁/指纹变化 | 中 | 现有 `test_sdk_*` 快照测试覆盖；补丁生成逻辑不随能力注册表变动 |
| 大文件拆分引入回归 | 中 | 拆分只做移动与再导出，不改行为；每个 PR 只拆一个文件 |

回滚策略：
- 能力注册表：环境变量 `AIOPS_CAPABILITY_COMPAT=1` 回退旧静态分发。
- 工具插件门禁：`AIOPS_TOOL_PLUGIN_GATE=off` 回退全量内置工具。
- 前端 UI：manifest 接口返回空列表即回到纯静态路由。
- 数据库：保留旧列一版本；迁移脚本提供反向 SQL。

## 8. 总验收清单

- [ ] 仓库已初始化 Git，`.gitignore` 生效，根目录无运行产物
- [ ] `ruff check` / `ruff format --check` / `mypy app/core` / `npm run lint` / `npm run typecheck` 全绿
- [ ] CI 执行后端 + 前端测试，失败阻断合并
- [ ] 新增搜索 provider 只加一个文件，`/providers` 自动出现
- [ ] 新增 IM 渠道只加一个文件，设置页自动出现
- [ ] 停用 `dsh-shell-tools` 插件后 Agent 无 `shell__exec`；启用后恢复
- [ ] 插件 UI 声明可动态挂载/卸载菜单
- [ ] `platform_capabilities.py` < 100 行，静态 `CAPABILITIES` 字典删除
- [ ] `web_search.py` / `im_notify.py` 无 provider 名硬编码
- [ ] 超大文件全部拆分或列入白名单
- [ ] 裸 `except Exception` 清零（顶层兜底除外且必须记日志）
- [ ] Skills 与插件使用同一启用链路（或按方案 B 明确标注）
- [ ] 现有 `pytest` 全部通过；前端关键组件有测试

## 9. 附录：示例

### 9.1 搜索 provider 模块样例

```python
# app/core/capabilities/providers/search_example.py
from ..registry import capability

@capability("search.example", kind="search", title="Example 搜索", plugin_key="dsh-web-search")
class ExampleProvider:
    free = True
    requires_api_key = False
    requires_base_url = False

    def check(self, cfg: dict) -> None:
        return None

    def search(self, cfg: dict, query: str, max_results: int, include_date: bool) -> list[dict]:
        return []
```

### 9.2 插件 UI 清单样例

```json
{
  "key": "demo-plugin",
  "kind": "tool",
  "ui": {
    "routes": [
      {"path": "/plugins/demo", "name": "plugin-demo", "title": "演示插件", "icon": "Grid", "component": "demo/DemoView"}
    ]
  }
}
```

### 9.3 第一批可立即执行的 6 项

1. `git init` + `.gitignore` + 清理根目录产物。
2. 后端 `pyproject.toml`（ruff/format/mypy）+ 前端 eslint/prettier + `lint` 脚本。
3. 新建 `capabilities/{types,registry}.py` 与契约测试（不动现有逻辑）。
4. 迁移 `search_*` 到 providers 目录（先双读，`web_search.py` 保留兼容视图）。
5. 内置工具组增加 `plugin_key` 元数据并 seed 5 个内置插件（先不切换装配）。
6. `Plugin.ui` 列 + `/api/plugins/ui-manifest` 空实现 + 前端动态路由骨架。
