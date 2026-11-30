"""会话按登录用户隔离：creator 绑定、越权 403、管理员可见全部。"""
from __future__ import annotations

import httpx

from conftest import BASE_URL


def _client_for(username: str) -> httpx.Client:
    from app.core.security import issue_token

    _ensure_operator(username)
    return httpx.Client(
        base_url=BASE_URL,
        timeout=30,
        headers={"Authorization": f"Bearer {issue_token(username)}"},
    )


def _ensure_operator(username: str) -> None:
    """确保测试用户存在并拥有运维人员角色（含会话读写与对话权限）。"""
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
            role = db.query(Role).filter(Role.name == "运维人员").first()
            if role is not None:
                db.add(UserRole(user_id=user.id, role_id=role.id))
        db.commit()


def test_session_bound_to_creator(client):
    resp = client.post("/api/sessions", json={"title": "admin 私有会话"})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["user_id"] == "admin"

    # 自己的会话可正常读取
    assert client.get(f"/api/sessions/{body['id']}").status_code == 200


def test_other_user_cannot_access_or_list(client):
    resp = client.post("/api/sessions", json={"title": "仅 admin 可见"})
    session_id = resp.json()["id"]

    with _client_for("bob") as bob:
        listed = bob.get("/api/sessions").json()
        assert all(item["id"] != session_id for item in listed)

        assert bob.get(f"/api/sessions/{session_id}").status_code == 403
        assert bob.get(f"/api/sessions/{session_id}/messages").status_code == 403
        assert bob.patch(f"/api/sessions/{session_id}", json={"title": "x"}).status_code == 403
        assert bob.delete(f"/api/sessions/{session_id}").status_code == 403

    # admin 仍可见
    ids = [item["id"] for item in client.get("/api/sessions").json()]
    assert session_id in ids


def test_bob_sees_only_own_sessions(client):
    with _client_for("bob") as bob:
        created = bob.post("/api/sessions", json={"title": "bob 的会话"})
        assert created.status_code == 201
        bob_session_id = created.json()["id"]
        assert created.json()["user_id"] == "bob"

        listed = bob.get("/api/sessions").json()
        assert bob_session_id in [item["id"] for item in listed]
        assert listed and all(item["user_id"] in (None, "bob") for item in listed)

    # admin 可见全部（含 bob 的会话）
    admin_ids = [item["id"] for item in client.get("/api/sessions").json()]
    assert bob_session_id in admin_ids

    # 清理
    client.delete(f"/api/sessions/{bob_session_id}")
