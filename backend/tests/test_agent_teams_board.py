"""多 Agent 协作看板：内置插件注册、平台能力、团队列表/详情 API。"""
from __future__ import annotations

import json
import uuid

import pytest

CAPABILITIES_EXPECTED = {
    "agent_teams_status",
    "agent_teams_list_teams",
    "agent_teams_team_detail",
    "agent_teams_plan",
}


def _team_state(team_id: str, session_id: str) -> dict:
    return {
        "team_id": team_id,
        "run_id": "run-board",
        "session_id": session_id,
        "team_name": "磁盘告警协作组",
        "goal": "排查磁盘使用率告警并给出处置建议",
        "status": "completed",
        "phase": "completed",
        "plan_source": "template",
        "plan_warning": "",
        "members": [
            {
                "name": "分析员",
                "role": "需求分析与任务拆解",
                "description": "",
                "status": "completed",
                "task_id": "t1",
                "output": "已定位",
                "model": "deepseek-v4-flash",
            },
            {
                "name": "执行员",
                "role": "方案执行",
                "description": "",
                "status": "completed",
                "task_id": "t2",
                "output": "已清理",
                "model": "deepseek-v4-flash",
            },
        ],
        "tasks": [
            {
                "id": "t1",
                "subject": "分析磁盘增长来源",
                "assignee": "分析员",
                "dependencies": [],
                "status": "completed",
                "result_preview": "日志目录占用 82%",
                "error": "",
                "duration_ms": 1200,
            },
            {
                "id": "t2",
                "subject": "清理并配置轮转策略",
                "assignee": "执行员",
                "dependencies": ["t1"],
                "status": "completed",
                "result_preview": "已清理 12GB",
                "error": "",
                "duration_ms": 2400,
            },
        ],
        "started_at": 1700000000000,
        "ended_at": 1700000004000,
        "duration_ms": 4000,
    }


@pytest.fixture()
def seeded_team(client):
    """落一条团队运行记录，供列表/详情/能力测试复用。"""
    from app.database import SessionLocal
    from app.models import AgentTeamRun

    session_id = client.post("/api/sessions", json={"title": "看板测试会话"}).json()["id"]
    team_id = f"team{uuid.uuid4().hex[:12]}"
    with SessionLocal() as db:
        db.add(
            AgentTeamRun(
                id=team_id,
                session_id=session_id,
                run_id="run-board",
                goal="排查磁盘使用率告警并给出处置建议",
                status="completed",
                state=_team_state(team_id, session_id),
            )
        )
        db.commit()
    yield {"team_id": team_id, "session_id": session_id}
    with SessionLocal() as db:
        row = db.get(AgentTeamRun, team_id)
        if row is not None:
            db.delete(row)
            db.commit()


def test_builtin_plugin_registered(client):
    """dsh-agent-teams 以内置插件形式注册，工具都指向进程内能力。"""
    plugins = client.get("/api/plugins").json()
    plugin = next((p for p in plugins if p["key"] == "dsh-agent-teams"), None)
    assert plugin is not None, "内置插件 dsh-agent-teams 未注册"
    assert plugin["origin"] == "builtin"
    assert plugin["kind"] == "tool"
    assert plugin["enabled"] is True
    capabilities = {tool["capability"] for tool in plugin["tools"]}
    assert capabilities == CAPABILITIES_EXPECTED


def test_capabilities_registered():
    from app.core import platform_capabilities as pc
    from app.core.agent_team import get_agent_team_config
    from app.database import SessionLocal

    for name in CAPABILITIES_EXPECTED:
        spec = pc.CAPABILITIES[name]
        assert spec["description"] and spec["handler"]

    status = json.loads(pc.dispatch("agent_teams_status", {}))
    assert "config" in status and "total_teams" in status

    # 模板模式 + 质量门禁：拆出 分析→实现→验证→审查→集成 五步主链
    with SessionLocal() as db:
        config = get_agent_team_config(db)
        config.planning_mode = "template"
        config.quality_gate = True
        db.commit()
    plan = json.loads(pc.dispatch("agent_teams_plan", {"goal": "排查数据库连接池耗尽"}))
    assert plan["source"] == "template"
    assert [task["id"] for task in plan["tasks"]] == ["t1", "t2", "t3", "t4", "t5"]
    assert plan["tasks"][1]["dependencies"] == []


def test_capability_team_detail(seeded_team):
    from app.core import platform_capabilities as pc

    listed = json.loads(pc.dispatch("agent_teams_list_teams", {"limit": 50}))
    assert any(item["team_id"] == seeded_team["team_id"] for item in listed)

    detail = json.loads(
        pc.dispatch("agent_teams_team_detail", {"team_id": seeded_team["team_id"]})
    )
    assert detail["summary"]["task_completed"] == 2
    assert detail["team"]["goal"].startswith("排查磁盘")


def test_auth_required(base_url):
    import httpx

    assert httpx.get(f"{base_url}/api/agent-teams/teams", timeout=10).status_code == 401


def test_list_teams(client, seeded_team):
    resp = client.get("/api/agent-teams/teams", params={"limit": 50})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] >= 1
    item = next(t for t in body["teams"] if t["team_id"] == seeded_team["team_id"])
    assert item["team_name"] == "磁盘告警协作组"
    assert item["member_count"] == 2
    assert item["task_total"] == 2
    assert item["task_completed"] == 2
    assert item["task_failed"] == 0
    assert item["status"] == "completed"
    assert item["session_id"] == seeded_team["session_id"]


def test_team_detail_and_404(client, seeded_team):
    resp = client.get(f"/api/agent-teams/teams/{seeded_team['team_id']}")
    assert resp.status_code == 200, resp.text
    team = resp.json()["team"]
    assert team["team_id"] == seeded_team["team_id"]
    assert [task["status"] for task in team["tasks"]] == ["completed", "completed"]
    assert team["tasks"][1]["dependencies"] == ["t1"]

    assert client.get("/api/agent-teams/teams/not-exists").status_code == 404


def test_delete_session_cleans_team_runs(client, seeded_team):
    """删除会话时同步清理团队快照，避免看板出现打不开的孤儿记录。"""
    assert client.delete(f"/api/sessions/{seeded_team['session_id']}").status_code == 204
    listed = client.get("/api/agent-teams/teams", params={"limit": 200}).json()["teams"]
    assert all(item["team_id"] != seeded_team["team_id"] for item in listed)
