"""短信平台配置测试：掩码读写、调试/网关发送、平台签名与权限门控。"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx

from app.core.sms_auth import aliyun_signature, huawei_wsse_headers


def _payload(**overrides) -> dict:
    base = {
        "enabled": True,
        "provider": "debug",
        "code_ttl_sec": 300,
        "resend_sec": 60,
        "template_param": "code",
        "webhook_url": "",
        "webhook_token": "",
        "huawei_app_key": "",
        "huawei_app_secret": "",
        "huawei_app_url": "",
        "huawei_sender": "",
        "huawei_signature": "",
        "huawei_template_id": "",
        "aliyun_access_key_id": "",
        "aliyun_access_key_secret": "",
        "aliyun_region": "cn-hangzhou",
        "aliyun_sign_name": "",
        "aliyun_template_code": "",
    }
    base.update(overrides)
    return base


def test_sms_config_masks_secrets(client):
    resp = client.put(
        "/api/sms/config",
        json=_payload(
            provider="aliyun",
            aliyun_access_key_id="LTAI-test-key-id",
            aliyun_access_key_secret="aliyun-secret-12345678",
            aliyun_sign_name="示例签名",
            aliyun_template_code="SMS_123456",
        ),
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["provider"] == "aliyun"
    assert data["aliyun_access_key_id"] == "LTAI-test-key-id"
    assert data["aliyun_access_key_secret"] == "aliy****5678"

    # 掩码回传时保留原密钥
    resp = client.put("/api/sms/config", json=_payload(provider="aliyun", aliyun_access_key_secret="aliy****5678"))
    assert resp.status_code == 200
    assert resp.json()["aliyun_access_key_secret"] == "aliy****5678"
    # 恢复调试模式，避免影响其他用例
    client.put("/api/sms/config", json=_payload())


def test_sms_providers_and_debug_test_send(client):
    resp = client.get("/api/sms/providers")
    assert resp.status_code == 200
    providers = {row["provider"] for row in resp.json()}
    assert {"debug", "webhook", "huawei", "aliyun"} <= providers

    client.put("/api/sms/config", json=_payload(provider="debug", enabled=True))
    resp = client.post("/api/sms/test", json={"phone": "13800001111"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["delivered"] is False
    assert data["debug_code"] == "123456"

    # 手机号格式非法（长度合法）直接拒绝
    assert client.post("/api/sms/test", json={"phone": "12345678901"}).status_code == 400


def test_sms_webhook_channel_delivers(client):
    received: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            received.append({"body": body, "token": self.headers.get("X-Auth-Token")})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok": true}')

        def log_message(self, *args):  # noqa: D102
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        client.put(
            "/api/sms/config",
            json=_payload(
                provider="webhook",
                webhook_url=f"http://127.0.0.1:{server.server_port}/sms",
                webhook_token="gw-token",
            ),
        )
        resp = client.post("/api/sms/test", json={"phone": "13800002222"})
        assert resp.status_code == 200, resp.text
        assert resp.json()["delivered"] is True
        assert received, "未收到网关回调"
        assert received[0]["body"] == {"phone": "13800002222", "code": "123456", "ttl": 300}
        assert received[0]["token"] == "gw-token"

        # 未保存的表单参数也可直接测试（保存值仍为调试模式）
        client.put("/api/sms/config", json=_payload(provider="debug"))
        resp = client.post(
            "/api/sms/test",
            json={
                "phone": "13800004444",
                "config": _payload(
                    provider="webhook",
                    webhook_url=f"http://127.0.0.1:{server.server_port}/sms",
                    webhook_token="gw-token",
                ),
            },
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["delivered"] is True
        assert received[-1]["body"]["phone"] == "13800004444"
    finally:
        server.shutdown()
        client.put("/api/sms/config", json=_payload())


def test_signature_helpers():
    params = {
        "Action": "SendSms",
        "AccessKeyId": "LTAI-test",
        "PhoneNumbers": "13800001111",
        "TemplateParam": '{"code":"123456"}',
        "Timestamp": "2026-01-01T00:00:00Z",
    }
    first = aliyun_signature(params, "secret")
    second = aliyun_signature(dict(reversed(list(params.items()))), "secret")
    assert first == second, "参数顺序不应影响签名"
    assert aliyun_signature(params, "other") != first
    assert len(first) == 28 and first.endswith("=")

    headers = huawei_wsse_headers("app-key", "app-secret")
    assert headers["Authorization"].startswith("WSSE realm=")
    assert 'Username="app-key"' in headers["X-WSSE"]
    assert 'PasswordDigest="' in headers["X-WSSE"]


def test_sms_login_switch_follows_config(client, base_url):
    with httpx.Client(base_url=base_url, timeout=10) as anon:
        client.put("/api/sms/config", json=_payload(enabled=False))
        assert anon.get("/api/auth/login-methods").json()["sms_enabled"] is False
        assert anon.post("/api/auth/sms/code", json={"phone": "13800003333"}).status_code == 403

        client.put("/api/sms/config", json=_payload(enabled=True))
        assert anon.get("/api/auth/login-methods").json()["sms_enabled"] is True


def test_sms_config_requires_permission(client, base_url):
    resp = client.post(
        "/api/rbac/users",
        json={
            "username": "no_sms_user",
            "password": "pass1234",
            "display_name": "no_sms_user",
            "phone": "",
            "role_ids": [],
        },
    )
    assert resp.status_code == 201, resp.text
    with httpx.Client(base_url=base_url, timeout=10) as anon:
        token = anon.post(
            "/api/auth/login", json={"username": "no_sms_user", "password": "pass1234"}
        ).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert anon.get("/api/sms/config", headers=headers).status_code == 403
        assert anon.put("/api/sms/config", headers=headers, json=_payload()).status_code == 403
