"""运行时设置测试：GET/PUT /api/runtime/settings 与模式缓存。

conftest 已把环境变量 AIOPS_DSH_RUNTIME_MODE 设为 local，
用于验证「界面选择优先、其次环境变量默认值」的取值顺序。
"""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _reset_mode_cache():
    """每个用例前后清空进程内缓存，避免用例间污染（服务与测试同进程）。"""
    from app.core.runtime_mode import reset_runtime_mode_cache

    reset_runtime_mode_cache()
    yield
    reset_runtime_mode_cache()


def _put(client, mode: str):
    return client.put("/api/runtime/settings", json={"mode": mode})


def test_get_settings_defaults_to_env(client):
    """未写入数据库时取环境变量默认值（测试环境为 local）。"""
    resp = client.get("/api/runtime/settings")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["mode"] == "local"
    assert data["env_default"] == "local"
    assert isinstance(data["sdk_available"], bool)
    modes = {item["value"] for item in data["modes"]}
    assert modes == {"sdk", "local"}
    assert all(item["label"] and item["description"] for item in data["modes"])


def test_put_mode_persists_and_takes_effect(client):
    """切换为 sdk 后立即生效，且重新读取（缓存清空后）仍为 sdk。"""
    from app.core.runtime_mode import get_runtime_mode, reset_runtime_mode_cache

    resp = _put(client, "sdk")
    assert resp.status_code == 200, resp.text
    assert resp.json()["mode"] == "sdk"
    assert get_runtime_mode() == "sdk"

    # 清空缓存后从数据库重新加载，验证持久化
    reset_runtime_mode_cache()
    assert get_runtime_mode() == "sdk"
    assert client.get("/api/runtime/settings").json()["mode"] == "sdk"

    # 改回 local，避免影响后续用例（同一数据库会话）
    assert _put(client, "local").status_code == 200
    assert client.get("/api/runtime/settings").json()["mode"] == "local"


def test_put_mode_is_case_insensitive(client):
    """大小写与空白归一化。"""
    resp = _put(client, "  LOCAL ")
    assert resp.status_code == 200, resp.text
    assert resp.json()["mode"] == "local"


def test_put_invalid_mode_returns_400(client):
    """非法模式返回 400，且不改变当前生效模式。"""
    before = client.get("/api/runtime/settings").json()["mode"]
    resp = _put(client, "auto")
    assert resp.status_code == 400, resp.text
    assert "sdk" in resp.json()["detail"]
    assert client.get("/api/runtime/settings").json()["mode"] == before
