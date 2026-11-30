"""多 Agent 协作能力：状态、团队列表、团队详情与规划预览。"""
from __future__ import annotations

from typing import Any

from ..registry import capability
from ._platform_shared import (
    EMPTY_PARAMS,
    PLUGIN_AGENT_TEAMS,
    SessionLocal,
    _limit,
    _params,
)


def _team_config_brief(config: Any, plugin_enabled: bool = True) -> dict[str, Any]:
    from ...agent_team import config_roles

    return {
        "enabled": config.enabled,
        "plugin_enabled": plugin_enabled,
        "trigger": config.trigger,
        "max_members": config.max_members,
        "max_parallel": config.max_parallel,
        "max_tasks": config.max_tasks,
        "planning_mode": config.planning_mode,
        "task_timeout_s": config.task_timeout_s,
        "roles": [role["name"] for role in config_roles(config)],
    }


@capability(
    "agent_teams_status",
    kind="platform",
    title="协作状态",
    plugin_key=PLUGIN_AGENT_TEAMS,
    metadata={
        "description": "读取多 Agent 协作开关、团队运行统计与最近团队",
        "parameters": EMPTY_PARAMS,
    },
)
def agent_teams_status(_args: dict[str, Any]) -> dict[str, Any]:
    """多 Agent 协作开关、团队统计与最近一次团队运行。"""
    from ...agent_team import agent_teams_plugin_enabled, get_agent_team_config, list_team_runs

    with SessionLocal() as db:
        config = get_agent_team_config(db)
        plugin_enabled = agent_teams_plugin_enabled(db)
        teams = list_team_runs(db, limit=200)
        recent = teams[:3]
        counts = {"running": 0, "completed": 0, "failed": 0}
        for team in teams:
            status = str(team.get("status") or "")
            if status in counts:
                counts[status] += 1
        if not plugin_enabled:
            hint = "「多 Agent 协作」插件未启用，请先在设置 → 插件安装中启用该插件"
        elif config.enabled:
            hint = "在对话中发送「/team <目标>」即可发起多 Agent 协作"
        else:
            hint = "多 Agent 协作当前关闭，请先在设置 → 能力集成 → 多 Agent 协作中开启"
        return {
            "config": _team_config_brief(config, plugin_enabled),
            "total_teams": len(teams),
            "status_counts": counts,
            "recent_teams": recent,
            "hint": hint,
        }


@capability(
    "agent_teams_list_teams",
    kind="platform",
    title="团队列表",
    plugin_key=PLUGIN_AGENT_TEAMS,
    metadata={
        "description": "列出最近的团队运行（团队名、目标、状态、任务完成/失败统计）",
        "parameters": _params(
            {"limit": {"type": "integer", "description": "返回条数，1-50，默认 10"}}
        ),
    },
)
def agent_teams_list_teams(args: dict[str, Any]) -> list[dict[str, Any]]:
    """最近的团队运行列表（含任务进度统计）。"""
    from ...agent_team import list_team_runs

    with SessionLocal() as db:
        return list_team_runs(db, limit=_limit(args, 10, 50))


@capability(
    "agent_teams_team_detail",
    kind="platform",
    title="团队详情",
    plugin_key=PLUGIN_AGENT_TEAMS,
    metadata={
        "description": "查看单个团队的成员名册、任务图、依赖与产出",
        "parameters": _params({"team_id": {"type": "string", "description": "团队运行 id"}}, ["team_id"]),
    },
)
def agent_teams_team_detail(args: dict[str, Any]) -> dict[str, Any]:
    """单个团队的成员名册与任务图。"""
    from ...agent_team import get_team_state, team_summary

    team_id = str(args.get("team_id") or "").strip()
    if not team_id:
        raise ValueError("agent_teams_team_detail 需要 team_id 参数")
    with SessionLocal() as db:
        from ....models import AgentTeamRun

        row = db.get(AgentTeamRun, team_id)
        if row is None:
            raise ValueError(f"团队运行不存在: {team_id}")
        return {"summary": team_summary(row), "team": get_team_state(db, team_id)}


@capability(
    "agent_teams_plan",
    kind="platform",
    title="协作规划预览",
    plugin_key=PLUGIN_AGENT_TEAMS,
    metadata={
        "description": "按模板预览目标的任务拆解、负责人与依赖关系（不执行）",
        "parameters": _params({"goal": {"type": "string", "description": "要拆解的团队目标"}}, ["goal"]),
    },
)
def agent_teams_plan(args: dict[str, Any]) -> dict[str, Any]:
    """按模板规划预览任务拆解（不执行、不落库）。"""
    from ...agent_team import build_template_plan, get_agent_team_config

    goal = str(args.get("goal") or "").strip()
    if not goal:
        raise ValueError("agent_teams_plan 需要 goal 参数")
    with SessionLocal() as db:
        config = get_agent_team_config(db)
        plan = build_template_plan(config, goal, fast=config.planning_mode == "fast")
    return {
        "team_name": plan.team_name,
        "members": [
            {"name": member.name, "role": member.role, "description": member.description}
            for member in plan.members
        ],
        "tasks": [
            {
                "id": task.id,
                "subject": task.subject,
                "assignee": task.assignee,
                "dependencies": list(task.dependencies),
            }
            for task in plan.tasks
        ],
        "source": plan.source,
    }
