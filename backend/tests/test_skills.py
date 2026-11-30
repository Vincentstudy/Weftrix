"""技能：CRUD、启停、预设绑定生效范围与权限校验。

覆盖：
1. 技能的增删改查与重名校验；
2. 绑定技能后运行时上下文注入技能指令，未绑定预设不受影响；
3. 停用技能后即使仍绑定也不注入；
4. 删除技能自动从预设解绑；绑定不存在的技能返回 400；
5. 只读角色可查看技能列表但不能管理。
"""
from __future__ import annotations


def _create_skill(client, name: str, instruction: str, enabled: bool = True) -> dict:
    resp = client.post(
        "/api/skills",
        json={
            "name": name,
            "description": f"测试技能 {name}",
            "instruction": instruction,
            "enabled": enabled,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _create_preset(client, name: str, **extra) -> dict:
    body = {"name": name, "description": "test", "system_prompt": f"提示词 {name}", "mode": "standard"}
    body.update(extra)
    resp = client.post("/api/presets", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _bind_session(client, preset_id: str, title: str) -> str:
    resp = client.post("/api/sessions", json={"title": title, "preset_id": preset_id})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _context_for(session_id: str):
    from app.core.runtime_context import build_runtime_context
    from app.database import SessionLocal
    from app.models import ChatSession

    with SessionLocal() as db:
        session = db.get(ChatSession, session_id)
        return build_runtime_context(db, session)


def _ensure_viewer(username: str) -> str:
    """创建只读访客用户并返回其令牌（该角色含 skills.read，但不含 skills.manage）。"""
    from app.core.security import issue_token
    from app.database import SessionLocal
    from app.models import Role, User, UserRole

    with SessionLocal() as db:
        user = db.query(User).filter(User.username == username).first()
        if user is None:
            user = User(
                username=username,
                password_hash="",
                salt="",
                display_name=username,
                auth_source="local",
            )
            db.add(user)
            db.flush()
        if db.query(UserRole).filter(UserRole.user_id == user.id).count() == 0:
            role = db.query(Role).filter(Role.name == "只读访客").first()
            if role is not None:
                db.add(UserRole(user_id=user.id, role_id=role.id))
        db.commit()
    return issue_token(username)


# ---------------------------------------------------------------- CRUD
def test_skill_crud_and_toggle(client):
    created = _create_skill(client, "技能 CRUD 测试", "回答必须先给结论。")
    assert created["name"] == "技能 CRUD 测试"
    assert created["enabled"] is True
    # 开发者信息取当前登录用户；新建技能尚未绑定 Agent
    assert created["author"] == "admin"
    assert created["bound_agent_count"] == 0

    # 重名创建 409；重名更新 409
    resp = client.post(
        "/api/skills",
        json={"name": "技能 CRUD 测试", "description": "", "instruction": "x", "enabled": True},
    )
    assert resp.status_code == 409
    other = _create_skill(client, "技能 CRUD 测试 B", "指令 B")
    resp = client.put(
        f"/api/skills/{other['id']}",
        json={"name": "技能 CRUD 测试", "description": "", "instruction": "x", "enabled": True},
    )
    assert resp.status_code == 409

    # 更新内容与启停
    resp = client.put(
        f"/api/skills/{created['id']}",
        json={
            "name": created["name"],
            "description": "更新后的描述",
            "instruction": "回答必须先给结论，再给步骤。",
            "enabled": True,
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["instruction"] == "回答必须先给结论，再给步骤。"

    resp = client.post(f"/api/skills/{created['id']}/toggle")
    assert resp.status_code == 200, resp.text
    assert resp.json()["enabled"] is False

    rows = client.get("/api/skills").json()
    assert any(row["id"] == created["id"] and row["enabled"] is False for row in rows)

    # 删除后列表不再包含
    resp = client.delete(f"/api/skills/{created['id']}")
    assert resp.status_code == 204
    assert all(row["id"] != created["id"] for row in client.get("/api/skills").json())
    assert client.delete(f"/api/skills/{created['id']}").status_code == 404


# ---------------------------------------------------------------- 绑定生效范围
def test_bound_skill_injected_only_for_bound_preset(client):
    skill = _create_skill(client, "技能注入测试", "每次回答的最后一行必须单独输出：[技能生效] skill-probe")
    bound = _create_preset(client, "技能绑定预设", skill_ids=[skill["id"]])
    unbound = _create_preset(client, "技能未绑定预设")

    assert bound["skill_ids"] == [skill["id"]]
    assert unbound["skill_ids"] in (None, [])

    # 绑定数量随预设增加：列表接口返回 bound_agent_count
    row = next(item for item in client.get("/api/skills").json() if item["id"] == skill["id"])
    assert row["bound_agent_count"] == 1
    assert row["author"] == "admin"

    bound_ctx = _context_for(_bind_session(client, bound["id"], "技能绑定会话"))
    assert "【技能：技能注入测试】" in bound_ctx.system_prompt
    assert "[技能生效] skill-probe" in bound_ctx.system_prompt
    # 预设自身提示词仍然保留
    assert "提示词 技能绑定预设" in bound_ctx.system_prompt

    unbound_ctx = _context_for(_bind_session(client, unbound["id"], "技能未绑定会话"))
    assert "【技能：" not in unbound_ctx.system_prompt
    assert "skill-probe" not in unbound_ctx.system_prompt

    # 更新技能指令后立即生效（每次运行时重新解析绑定关系）
    client.put(
        f"/api/skills/{skill['id']}",
        json={
            "name": skill["name"],
            "description": skill["description"],
            "instruction": "更新后的技能指令：先输出风险等级。",
            "enabled": True,
        },
    )
    updated_ctx = _context_for(_bind_session(client, bound["id"], "技能更新会话"))
    assert "更新后的技能指令：先输出风险等级。" in updated_ctx.system_prompt
    assert "skill-probe" not in updated_ctx.system_prompt


def test_disabled_bound_skill_not_injected(client):
    skill = _create_skill(client, "停用技能测试", "停用状态下不应注入")
    preset = _create_preset(client, "停用技能绑定预设", skill_ids=[skill["id"]])

    enabled_ctx = _context_for(_bind_session(client, preset["id"], "停用技能启用态会话"))
    assert "停用状态下不应注入" in enabled_ctx.system_prompt

    client.post(f"/api/skills/{skill['id']}/toggle")
    disabled_ctx = _context_for(_bind_session(client, preset["id"], "停用技能停用态会话"))
    assert "停用状态下不应注入" not in disabled_ctx.system_prompt


def test_delete_skill_unbinds_presets(client):
    skill = _create_skill(client, "待删除联动技能", "指令")
    preset = _create_preset(client, "待解绑预设", skill_ids=[skill["id"]])
    assert preset["skill_ids"] == [skill["id"]]

    assert client.delete(f"/api/skills/{skill['id']}").status_code == 204
    row = next(p for p in client.get("/api/presets").json() if p["id"] == preset["id"])
    assert row["skill_ids"] == []

    ctx = _context_for(_bind_session(client, preset["id"], "解绑后会话"))
    assert "【技能：" not in ctx.system_prompt


def test_invalid_skill_binding_rejected(client):
    resp = client.post(
        "/api/presets",
        json={
            "name": "非法技能绑定预设",
            "description": "",
            "system_prompt": "",
            "mode": "standard",
            "skill_ids": ["not-exists"],
        },
    )
    assert resp.status_code == 400
    assert "技能不存在" in resp.json()["detail"]

    preset = _create_preset(client, "非法技能更新预设")
    resp = client.put(
        f"/api/presets/{preset['id']}",
        json={
            "name": preset["name"],
            "description": "",
            "system_prompt": "",
            "mode": "standard",
            "skill_ids": ["not-exists"],
        },
    )
    assert resp.status_code == 400


def test_skill_binding_deduplicated(client):
    skill = _create_skill(client, "去重技能", "指令")
    preset = _create_preset(client, "去重绑定预设", skill_ids=[skill["id"], skill["id"]])
    assert preset["skill_ids"] == [skill["id"]]
    ctx = _context_for(_bind_session(client, preset["id"], "去重绑定会话"))
    assert ctx.system_prompt.count("【技能：去重技能】") == 1


# ---------------------------------------------------------------- 权限
def test_skill_permissions_enforced(client):
    token = _ensure_viewer("skill-viewer")
    headers = {"Authorization": f"Bearer {token}"}

    # 只读访客：可查看，不可管理
    assert client.get("/api/skills", headers=headers).status_code == 200
    resp = client.post(
        "/api/skills",
        headers=headers,
        json={"name": "越权技能", "description": "", "instruction": "x", "enabled": True},
    )
    assert resp.status_code == 403
