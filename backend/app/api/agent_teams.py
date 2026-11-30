"""多 Agent 协作配置与团队快照 API。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..core.agent_team import (
    DEFAULT_ROLES,
    agent_teams_plugin_enabled,
    build_member_transcript,
    build_template_plan,
    get_agent_team_config,
    get_team_state,
    latest_team_state,
    list_team_runs,
    normalize_roles,
    plan_team,
    set_agent_teams_plugin_enabled,
)
from ..core.dsh_runtime import ModelParams
from ..core.security import assert_session, require_auth
from ..database import get_db
from ..models import AgentTeamRun, ModelConfig
from ..schemas import (
    AgentTeamConfigIn,
    AgentTeamConfigOut,
    AgentTeamLatestOut,
    AgentTeamListOut,
    AgentTeamMemberTranscriptOut,
    AgentTeamPlanOut,
    AgentTeamPlanPreviewIn,
)

router = APIRouter(prefix="/api/agent-teams", tags=["agent-teams"])


def _config_out(cfg: Any, plugin_enabled: bool = True) -> AgentTeamConfigOut:
    roles = normalize_roles(cfg.roles) or [dict(role) for role in DEFAULT_ROLES]
    return AgentTeamConfigOut(
        enabled=cfg.enabled,
        plugin_enabled=plugin_enabled,
        trigger=cfg.trigger,
        max_members=cfg.max_members,
        max_parallel=cfg.max_parallel,
        max_tasks=cfg.max_tasks,
        planning_mode=cfg.planning_mode,
        task_timeout_s=cfg.task_timeout_s,
        quality_gate=bool(cfg.quality_gate),
        member_model_config_id=cfg.member_model_config_id,
        roles=roles,
        updated_at=cfg.updated_at,
    )


def _active_model_params(db: Session) -> ModelParams:
    """预览编排使用当前激活模型；没有则返回空参数（自动走模板规划）。"""
    cfg = (
        db.query(ModelConfig)
        .filter(ModelConfig.is_active.is_(True))
        .order_by(ModelConfig.created_at.desc())
        .first()
    )
    if cfg is None:
        return ModelParams()
    return ModelParams(
        provider=cfg.provider,
        model=cfg.model,
        base_url=cfg.base_url,
        api_key=cfg.api_key,
        reasoning_effort=cfg.reasoning_effort,
        max_tokens=cfg.max_tokens,
    )


@router.get("/config", response_model=AgentTeamConfigOut)
def get_config(
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> AgentTeamConfigOut:
    """读取多 Agent 配置；roles 为空时返回内置默认角色供表单展示。"""
    return _config_out(get_agent_team_config(db), agent_teams_plugin_enabled(db))


@router.put("/config", response_model=AgentTeamConfigOut)
def update_config(
    body: AgentTeamConfigIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> AgentTeamConfigOut:
    """保存多 Agent 配置（权限由全局 RBAC 中间件按路径校验）。

    设置页的「开启多 Agent 协作」开关同时控制插件启停：保存开启即启用插件，
    保存关闭即停用插件，与「插件安装」页的开关保持同步。
    """
    if body.member_model_config_id and db.get(ModelConfig, body.member_model_config_id) is None:
        raise HTTPException(status_code=400, detail="成员模型配置不存在")
    cfg = get_agent_team_config(db)
    cfg.enabled = body.enabled
    cfg.trigger = body.trigger
    cfg.max_members = body.max_members
    cfg.max_parallel = body.max_parallel
    cfg.max_tasks = body.max_tasks
    cfg.planning_mode = body.planning_mode
    cfg.task_timeout_s = body.task_timeout_s
    cfg.quality_gate = body.quality_gate
    cfg.member_model_config_id = body.member_model_config_id or None
    cfg.roles = normalize_roles([role.model_dump() for role in body.roles])
    # 开关与插件启停同步：本页保存后插件页状态立即一致
    set_agent_teams_plugin_enabled(db, body.enabled)
    db.commit()
    db.refresh(cfg)
    return _config_out(cfg, agent_teams_plugin_enabled(db))


@router.post("/plan/preview", response_model=AgentTeamPlanOut)
async def preview_plan(
    body: AgentTeamPlanPreviewIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> AgentTeamPlanOut:
    """按当前配置预览任务拆解，不执行、不落库，用于设置页编排测试。"""
    cfg = get_agent_team_config(db)
    goal = body.goal.strip()
    if not goal:
        raise HTTPException(status_code=400, detail="请填写编排目标")
    if not body.use_model:
        plan = build_template_plan(cfg, goal, fast=cfg.planning_mode == "fast")
        warning = ""
    else:
        plan, warning = await plan_team(goal, cfg, _active_model_params(db))
    return AgentTeamPlanOut(
        team_name=plan.team_name,
        members=[
            {"name": member.name, "role": member.role, "description": member.description}
            for member in plan.members
        ],
        tasks=[
            {
                "id": task.id,
                "subject": task.subject,
                "assignee": task.assignee,
                "dependencies": list(task.dependencies),
                "stage": task.stage,
            }
            for task in plan.tasks
        ],
        source=plan.source,
        warning=warning,
    )


@router.get("/sessions/{session_id}/latest", response_model=AgentTeamLatestOut)
def get_latest_team(
    session_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> AgentTeamLatestOut:
    """返回会话最近一次团队快照，供切页/刷新恢复团队面板。"""
    assert_session(db, session_id, username)
    return AgentTeamLatestOut(team=latest_team_state(db, session_id))


@router.get("/teams", response_model=AgentTeamListOut)
def get_teams(
    limit: int = Query(default=50, ge=1, le=200),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> AgentTeamListOut:
    """团队看板：最近团队运行列表（含任务进度统计）。"""
    teams = list_team_runs(db, username=username, limit=limit)
    return AgentTeamListOut(teams=teams, total=len(teams))


@router.get("/teams/{team_id}", response_model=AgentTeamLatestOut)
def get_team(
    team_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> AgentTeamLatestOut:
    """团队看板详情：成员名册 + 任务图完整快照。"""
    row = db.get(AgentTeamRun, team_id)
    if row is None:
        raise HTTPException(status_code=404, detail="团队运行不存在")
    # 非 admin 只能查看自己（或历史无归属）会话的团队
    assert_session(db, row.session_id, username)
    return AgentTeamLatestOut(team=get_team_state(db, team_id))


@router.get(
    "/teams/{team_id}/members/{member_name}/transcript",
    response_model=AgentTeamMemberTranscriptOut,
)
def get_member_transcript(
    team_id: str,
    member_name: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> AgentTeamMemberTranscriptOut:
    """成员会话回放：任务提示 + 推理/输出 + 工具调用 + 完整产出。"""
    row = db.get(AgentTeamRun, team_id)
    if row is None:
        raise HTTPException(status_code=404, detail="团队运行不存在")
    assert_session(db, row.session_id, username)
    transcript = build_member_transcript(db, team_id, member_name)
    if transcript is None:
        raise HTTPException(status_code=404, detail="团队成员不存在")
    return AgentTeamMemberTranscriptOut(**transcript)
