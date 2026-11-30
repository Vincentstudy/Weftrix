"""LDAP 接入与 RBAC 权限管控测试：配置读写、连接降级、角色/用户授权与接口拦截。"""
from __future__ import annotations

import httpx


def _login(base_url: str, username: str, password: str, use_ldap: bool = False) -> httpx.Response:
    with httpx.Client(base_url=base_url, timeout=15) as anon:
        return anon.post(
            "/api/auth/login",
            json={"username": username, "password": password, "use_ldap": use_ldap},
        )


def test_permission_catalog_and_admin_me(client):
    resp = client.get("/api/rbac/permissions")
    assert resp.status_code == 200, resp.text
    groups = resp.json()
    codes = {item["code"] for group in groups for item in group["items"]}
    assert {"models.manage", "rbac.manage", "ldap.manage"} <= codes

    me = client.get("/api/auth/me").json()
    assert me["username"] == "admin"
    assert me["is_superuser"] is True
    assert "*" in me["permissions"]


def test_ldap_config_masked_and_seeded(client):
    resp = client.get("/api/ldap/config")
    assert resp.status_code == 200, resp.text
    cfg = resp.json()
    # 源码不预置真实目录凭据：默认单例为示例地址且停用，密码为空
    assert cfg["enabled"] is False
    assert cfg["server_url"].startswith("ldap://ldap.example.com")
    assert cfg["bind_password"] == ""
    assert cfg["bind_password_set"] is False
    assert cfg["default_role_id"], "默认应绑定 LDAP 用户角色"


def test_ldap_connection_failure_degrades_gracefully(client):
    """内网 LDAP 不可达时，测试接口返回可读错误而不是 500。"""
    payload = {
        "enabled": True,
        "server_url": "ldap://127.0.0.1:1",
        "bind_dn": "cn=admin,dc=example,dc=com",
        "bind_password": "",
        "base_dn": "dc=example,dc=com",
        "user_search_base": "ou=Example Corp,dc=example,dc=com",
        "user_filter": "(cn={username})",
        "user_dn_template": "",
        "use_starttls": False,
        "connect_timeout": 2,
        "default_role_id": None,
        "auto_create_user": True,
        "test_username": "",
        "test_password": "",
    }
    resp = client.post("/api/ldap/test", json=payload)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is False
    assert "绑定失败" in body["message"] or "无法连接" in body["message"]


def test_ldap_login_disabled_and_unreachable(base_url, client):
    original = client.get("/api/ldap/config").json()
    try:
        # 1) 停用 LDAP：登录应给出明确提示
        disabled = {**original, "enabled": False, "bind_password": ""}
        assert client.put("/api/ldap/config", json=disabled).status_code == 200
        resp = _login(base_url, "ldap-user", "whatever", use_ldap=True)
        assert resp.status_code == 401
        assert "LDAP 登录未启用" in resp.json()["detail"]

        # 2) 启用但服务器不可达：登录失败但错误可读，本地登录不受影响
        unreachable = {
            **original,
            "enabled": True,
            "server_url": "ldap://127.0.0.1:1",
            "connect_timeout": 2,
            "bind_password": "",
        }
        assert client.put("/api/ldap/config", json=unreachable).status_code == 200
        resp = _login(base_url, "ldap-user", "whatever", use_ldap=True)
        assert resp.status_code == 401
        detail = resp.json()["detail"]
        assert "LDAP 登录失败" in detail

        # 本地管理员登录始终可用
        local = _login(base_url, "admin", "admin123")
        assert local.status_code == 200
    finally:
        restored = {**original, "bind_password": ""}
        resp = client.put("/api/ldap/config", json=restored)
        assert resp.status_code == 200, resp.text


def test_role_and_user_management_enforces_permissions(base_url, client):
    # 创建受限角色：仅会话查看 + 模型查看
    resp = client.post(
        "/api/rbac/roles",
        json={
            "name": "测试受限角色",
            "description": "仅查看会话与模型",
            "permissions": ["sessions.read", "models.read"],
        },
    )
    assert resp.status_code == 201, resp.text
    role_id = resp.json()["id"]

    # 未知权限码被拒绝；通配符 * 被拒绝
    assert client.post(
        "/api/rbac/roles",
        json={"name": "非法角色", "permissions": ["unknown.code"]},
    ).status_code == 400
    assert client.post(
        "/api/rbac/roles",
        json={"name": "通配角色", "permissions": ["*"]},
    ).status_code == 400

    # 创建本地用户并绑定受限角色
    resp = client.post(
        "/api/rbac/users",
        json={
            "username": "rbac_limited",
            "password": "Passw0rd!",
            "display_name": "受限用户",
            "role_ids": [role_id],
        },
    )
    assert resp.status_code == 201, resp.text
    user_id = resp.json()["id"]
    assert resp.json()["roles"][0]["id"] == role_id

    login = _login(base_url, "rbac_limited", "Passw0rd!")
    assert login.status_code == 200, login.text
    token = login.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    with httpx.Client(base_url=base_url, timeout=30, headers=headers) as limited:
        # 只读权限可访问模型列表
        assert limited.get("/api/models").status_code == 200
        # 无管理权限：写模型、访问 RBAC/LDAP 设置均 403
        assert limited.post("/api/models", json={"name": "rbac-limit-model"}).status_code == 403
        assert limited.get("/api/rbac/roles").status_code == 403
        assert limited.get("/api/ldap/config").status_code == 403

        # 提升角色权限后，同一令牌立即生效（权限每次请求从库中解析）
        updated = client.put(
            f"/api/rbac/roles/{role_id}",
            json={
                "name": "测试受限角色",
                "description": "查看 + 模型管理",
                "permissions": ["sessions.read", "models.read", "models.manage"],
            },
        )
        assert updated.status_code == 200, updated.text
        created = limited.post("/api/models", json={"name": "rbac-limit-model"})
        assert created.status_code == 201, created.text
        model_id = created.json()["id"]
        assert limited.delete(f"/api/models/{model_id}").status_code == 204

    # 角色仍被用户占用时不可删除
    assert client.delete(f"/api/rbac/roles/{role_id}").status_code == 409

    # 重新分配为只读访客角色
    roles = {role["name"]: role["id"] for role in client.get("/api/rbac/roles").json()}
    assert client.put(
        f"/api/rbac/users/{user_id}/roles",
        json={"role_ids": [roles["只读访客"]]},
    ).status_code == 200

    # 解除占用后角色可删除
    assert client.delete(f"/api/rbac/roles/{role_id}").status_code == 204


def test_admin_reset_local_user_password(client, base_url):
    """管理员可为本地用户重置密码：新密码立即生效，旧密码失效。"""
    resp = client.post(
        "/api/rbac/users",
        json={"username": "pwd_reset_user", "password": "OldPass1!", "display_name": "改密测试"},
    )
    assert resp.status_code == 201, resp.text
    user_id = resp.json()["id"]
    assert _login(base_url, "pwd_reset_user", "OldPass1!").status_code == 200

    resp = client.put(f"/api/rbac/users/{user_id}/password", json={"password": "NewPass2!"})
    assert resp.status_code == 200, resp.text
    assert _login(base_url, "pwd_reset_user", "OldPass1!").status_code == 401
    assert _login(base_url, "pwd_reset_user", "NewPass2!").status_code == 200

    # 空密码被参数校验拒绝
    assert client.put(
        f"/api/rbac/users/{user_id}/password", json={"password": ""}
    ).status_code == 422


def test_cannot_reset_external_user_password(client):
    """外部认证账号（LDAP）不允许在平台内重置密码。"""
    from app.database import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        user = User(
            username="ext_pwd_user",
            password_hash="",
            salt="",
            auth_source="ldap",
            display_name="外部用户",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        user_id = user.id

    resp = client.put(f"/api/rbac/users/{user_id}/password", json={"password": "Whatever1!"})
    assert resp.status_code == 403, resp.text
