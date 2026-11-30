"""手机验证码登录测试：发送、频控、错误码、登录成功与手机号绑定校验。"""
from __future__ import annotations

import httpx

PHONE = "13900002222"


def _create_user(client: httpx.Client, username: str, phone: str = "") -> dict:
    resp = client.post(
        "/api/rbac/users",
        json={
            "username": username,
            "password": "pass1234",
            "display_name": username,
            "phone": phone,
            "role_ids": [],
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_login_methods_expose_sms(base_url):
    with httpx.Client(base_url=base_url, timeout=10) as anon:
        resp = anon.get("/api/auth/login-methods")
        assert resp.status_code == 200
        assert resp.json()["sms_enabled"] is True


def test_sms_login_flow(client, base_url):
    user = _create_user(client, "sms_user", PHONE)
    assert user["phone"] == PHONE

    with httpx.Client(base_url=base_url, timeout=10) as anon:
        # 未绑定手机号：明确提示联系管理员
        resp = anon.post("/api/auth/sms/code", json={"phone": "13900009999"})
        assert resp.status_code == 404

        # 格式错误（长度合法但不是手机号）
        resp = anon.post("/api/auth/sms/code", json={"phone": "12345678901"})
        assert resp.status_code == 400

        resp = anon.post("/api/auth/sms/code", json={"phone": PHONE})
        assert resp.status_code == 200, resp.text
        code = resp.json()["debug_code"]
        assert len(code) == 6

        # 60 秒内重复发送被频控
        resp = anon.post("/api/auth/sms/code", json={"phone": PHONE})
        assert resp.status_code == 429

        # 错误验证码
        resp = anon.post("/api/auth/sms/login", json={"phone": PHONE, "code": "000000"})
        assert resp.status_code == 401

        # 正确验证码登录成功，并可用返回的令牌访问 /auth/me
        resp = anon.post("/api/auth/sms/login", json={"phone": PHONE, "code": code})
        assert resp.status_code == 200, resp.text
        token = resp.json()["token"]
        resp = anon.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.json()["username"] == "sms_user"


def test_bind_phone_conflict_and_unbind(client):
    first = _create_user(client, "sms_bind_a", "13700003333")
    assert first["phone"] == "13700003333"

    # 同一手机号不能绑定到第二个账号
    resp = client.post(
        "/api/rbac/users",
        json={
            "username": "sms_bind_b",
            "password": "pass1234",
            "display_name": "sms_bind_b",
            "phone": "13700003333",
            "role_ids": [],
        },
    )
    assert resp.status_code == 409

    user = _create_user(client, "sms_bind_c")
    assert user["phone"] == ""

    resp = client.put(f"/api/rbac/users/{user['id']}/phone", json={"phone": "13600004444"})
    assert resp.status_code == 200
    assert resp.json()["phone"] == "13600004444"

    # 传空字符串表示解绑
    resp = client.put(f"/api/rbac/users/{user['id']}/phone", json={"phone": ""})
    assert resp.status_code == 200
    assert resp.json()["phone"] == ""

    # 解绑后该手机号不再能获取验证码
    resp = client.post("/api/auth/sms/code", json={"phone": "13600004444"})
    assert resp.status_code == 404
