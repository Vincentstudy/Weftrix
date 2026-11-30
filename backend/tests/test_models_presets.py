"""模型配置与 Preset API 测试。"""
from __future__ import annotations


def test_model_config_crud_and_activate(client):
    # 默认配置已在启动时播种
    resp = client.get("/api/models")
    assert resp.status_code == 200
    assert any(m["name"] == "default" and m["is_active"] for m in resp.json())

    # 创建
    resp = client.post(
        "/api/models",
        json={
            "name": "deepseek-reasoner",
            "provider": "deepseek-official",
            "model": "deepseek-v4-pro",
            "reasoning_effort": "max",
            "max_tokens": 49152,
        },
    )
    assert resp.status_code == 201, resp.text
    cfg = resp.json()
    assert cfg["is_active"] is False

    # 重名冲突
    resp = client.post("/api/models", json={"name": "deepseek-reasoner", "model": "x"})
    assert resp.status_code == 409

    # 更新
    resp = client.put(f"/api/models/{cfg['id']}", json={**cfg, "max_tokens": 8192})
    assert resp.status_code == 200
    assert resp.json()["max_tokens"] == 8192

    # 激活切换：旧的默认失效
    resp = client.post(f"/api/models/{cfg['id']}/activate")
    assert resp.json()["is_active"] is True
    models = client.get("/api/models").json()
    assert sum(1 for m in models if m["is_active"]) == 1

    # 删除后回退默认激活
    client.delete(f"/api/models/{cfg['id']}")
    models = client.get("/api/models").json()
    assert all(m["name"] != "deepseek-reasoner" for m in models)


def test_preset_crud_and_activate(client):
    resp = client.get("/api/presets")
    assert any(p["name"] == "标准模式" and p["is_active"] for p in resp.json())

    resp = client.post(
        "/api/presets",
        json={"name": "运维专家（自定义）", "description": "运维场景", "system_prompt": "你是资深 SRE。"},
    )
    assert resp.status_code == 201, resp.text
    preset = resp.json()

    resp = client.post("/api/presets", json={"name": "运维专家（自定义）"})
    assert resp.status_code == 409

    resp = client.put(f"/api/presets/{preset['id']}", json={**preset, "description": "更新后"})
    assert resp.json()["description"] == "更新后"

    resp = client.post(f"/api/presets/{preset['id']}/activate")
    assert resp.json()["is_active"] is True
    presets = client.get("/api/presets").json()
    assert sum(1 for p in presets if p["is_active"]) == 1


def test_preset_affects_run(client):
    """激活的 Preset 应进入运行时上下文（本地运行时在回复中回显）。"""
    resp = client.post(
        "/api/presets",
        json={"name": "回显测试", "system_prompt": "PRESET_MARKER_123"},
    )
    preset_id = resp.json()["id"]
    client.post(f"/api/presets/{preset_id}/activate")

    resp = client.post("/api/sessions", json={"title": "preset 验证"})
    session_id = resp.json()["id"]
    resp = client.post(f"/api/chat/sessions/{session_id}/runs", data={"text": "hi"})
    run_id = resp.json()["run_id"]

    import json as _json

    final_text = ""
    with client.stream("GET", f"/api/chat/sessions/{session_id}/runs/{run_id}/stream") as resp:
        for line in resp.iter_lines():
            if line.startswith("data: "):
                event = _json.loads(line[6:])
                if event["event_type"] == "run/end":
                    final_text = event["payload"]["final_response"]
    assert "PRESET_MARKER_123" in final_text

