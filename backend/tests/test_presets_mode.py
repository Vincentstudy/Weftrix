"""多模式 Preset：播种三条模式 + 列表按 mode 过滤。"""
from __future__ import annotations


def test_seeded_presets_have_modes(client):
    presets = client.get("/api/presets").json()
    by_name = {p["name"]: p for p in presets}
    assert by_name["标准模式"]["mode"] == "standard"
    assert by_name["运维专家"]["mode"] == "aiops"
    assert by_name["编程模式"]["mode"] == "coding"
    assert by_name["创造模式"]["mode"] == "creator"
    # 编程模式需要覆盖「改代码 → 运行 → 自测」的闭环
    coding_prompt = by_name["编程模式"]["system_prompt"]
    assert "shell__exec" in coding_prompt
    assert "自测" in coding_prompt or "测试" in coding_prompt


def test_filter_presets_by_mode(client):
    for name, mode in (
        ("测试标准", "standard"),
        ("测试运维", "aiops"),
        ("测试编程", "coding"),
        ("测试创造", "creator"),
    ):
        resp = client.post(
            "/api/presets",
            json={"name": name, "description": "mode test", "system_prompt": "x", "mode": mode},
        )
        assert resp.status_code == 201, resp.text

    aiops = client.get("/api/presets", params={"mode": "aiops"}).json()
    assert aiops and all(p["mode"] == "aiops" for p in aiops)
    assert any(p["name"] == "测试运维" for p in aiops)

    coding = client.get("/api/presets", params={"mode": "coding"}).json()
    assert coding and all(p["mode"] == "coding" for p in coding)
    assert any(p["name"] == "测试编程" for p in coding)

    creator = client.get("/api/presets", params={"mode": "creator"}).json()
    assert creator and all(p["mode"] == "creator" for p in creator)

    all_presets = client.get("/api/presets").json()
    assert {"standard", "aiops", "coding", "creator"} <= {p["mode"] for p in all_presets}


def test_invalid_mode_rejected(client):
    resp = client.post(
        "/api/presets",
        json={"name": "非法模式", "system_prompt": "x", "mode": "unknown"},
    )
    assert resp.status_code == 422, resp.text
