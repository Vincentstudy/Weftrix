"""Preset 生效范围与健壮性：插件 / MCP / 系统提示词 / 绑定关系。

覆盖：
1. Preset 的插件白名单只注入选中插件（指令 + 工具），[] 表示全部关闭；
2. Preset 的 MCP 白名单只生成对应服务器的 patch，[] 表示全部关闭；
3. 会话绑定 Preset 后运行时上下文使用它，切换绑定立即生效；
4. 删除默认 Preset 自动提升备用项、解绑会话、清理 patch 目录；
5. 重名更新返回 409、绑定不存在的 Preset 返回 400。
"""
from __future__ import annotations

from pathlib import Path

import pytest


def _create_plugin(client, key: str, kind: str = "prompt", enabled: bool = True) -> dict:
    tools = (
        [
            {
                "name": "probe_health",
                "description": "健康检查",
                "parameters": {"type": "object", "properties": {}},
                "request": {"method": "GET", "url": "http://127.0.0.1:1/noop"},
            }
        ]
        if kind == "tool"
        else []
    )
    resp = client.post(
        "/api/plugins",
        json={
            "key": key,
            "name": f"测试插件 {key}",
            "kind": kind,
            "enabled": enabled,
            "system_prompt": f"插件指令 {key}",
            "tools": tools,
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


def _add_mcp_server(name: str, enabled: bool = True) -> str:
    """直接落库创建 MCP 服务器，避免测试期真实连网。"""
    from app.database import SessionLocal
    from app.models import McpServer

    with SessionLocal() as db:
        server = McpServer(name=name, transport="streamable-http", url="http://127.0.0.1:1/mcp")
        server.enabled = enabled
        db.add(server)
        db.commit()
        db.refresh(server)
        return server.id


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


# ---------------------------------------------------------------- 插件生效范围
def test_plugin_whitelist_filters_prompt_and_tools(client):
    prompt_plugin = _create_plugin(client, "preset-probe-prompt")
    tool_plugin = _create_plugin(client, "preset-probe-tool", kind="tool", enabled=False)

    preset = _create_preset(
        client, "插件白名单 Preset", plugin_ids=[prompt_plugin["id"], tool_plugin["id"]]
    )
    session_id = _bind_session(client, preset["id"], "插件白名单会话")
    ctx = _context_for(session_id)

    # 禁用的工具插件不注入，启用的指令插件注入
    assert ctx.plugin_tools == ()
    assert "preset-probe-prompt" in ctx.plugin_prompt
    assert "preset-probe-tool" not in ctx.plugin_prompt

    # 启用工具插件后其工具进入 tools 列表，命名带 plugin__ 命名空间
    client.put(
        f"/api/plugins/{tool_plugin['id']}",
        json={
            "key": "preset-probe-tool",
            "name": "测试插件 preset-probe-tool",
            "kind": "tool",
            "enabled": True,
            "system_prompt": "插件指令 preset-probe-tool",
            "tools": [
                {
                    "name": "probe_health",
                    "description": "健康检查",
                    "parameters": {"type": "object", "properties": {}},
                    "request": {"method": "GET", "url": "http://127.0.0.1:1/noop"},
                }
            ],
        },
    )
    ctx = _context_for(session_id)
    names = [spec["function"]["name"] for spec in ctx.plugin_tools]
    assert names == ["plugin__preset-probe-tool__probe_health"]

    # [] = 全部关闭
    empty_preset = _create_preset(client, "插件全关 Preset", plugin_ids=[])
    empty_session = _bind_session(client, empty_preset["id"], "插件全关会话")
    empty_ctx = _context_for(empty_session)
    assert empty_ctx.plugin_tools == ()
    assert empty_ctx.plugin_prompt == ""


# ---------------------------------------------------------------- MCP 生效范围
def test_mcp_whitelist_scopes_patches(client):
    from app.config import settings
    from app.core.mcp_registry import load_patches_for_preset
    from app.database import SessionLocal
    from app.models import Preset

    server_a = _add_mcp_server("preset-probe-a")
    server_b = _add_mcp_server("preset-probe-b")
    server_off = _add_mcp_server("preset-probe-off", enabled=False)
    preset = _create_preset(
        client, "MCP 白名单 Preset", mcp_server_ids=[server_a, server_b, server_off]
    )

    preset_ctx = _context_for(_bind_session(client, preset["id"], "MCP 会话"))
    # 禁用的服务器被排除
    assert set(preset_ctx.mcp_server_names) == {"preset-probe-a", "preset-probe-b"}

    patches_dir = Path(settings.patches_dir) / f"preset-{preset['id']}"
    files = sorted(p.name for p in patches_dir.glob("*-mcp-*.patch.yml"))
    assert len(files) == 2
    # patch 为 YAML（DSH 清单格式），校验两条内容各自绑定不同服务器
    contents = [(patches_dir / f).read_text(encoding="utf-8") for f in files]
    assert sum("serverName: preset-probe-a" in c for c in contents) == 1
    assert sum("serverName: preset-probe-b" in c for c in contents) == 1

    # [] = 全部关闭：目录被清空
    off_preset = _create_preset(client, "MCP 全关 Preset", mcp_server_ids=[])
    off_ctx = _context_for(_bind_session(client, off_preset["id"], "MCP 全关会话"))
    assert off_ctx.mcp_server_names == ()
    with SessionLocal() as db:
        assert load_patches_for_preset(db, db.get(Preset, off_preset["id"])) == ()

    # 无 Preset（None）时继承全部已启用服务器（兼容旧数据）
    inherit_preset = _create_preset(client, "MCP 继承 Preset")
    with SessionLocal() as db:
        inherited = load_patches_for_preset(db, db.get(Preset, inherit_preset["id"]))
    assert len(inherited) >= 2


# ---------------------------------------------------------------- 会话绑定切换
def test_session_rebind_preset_takes_effect(client):
    first = _create_preset(client, "绑定测试 A", system_prompt="提示词 A")
    second = _create_preset(client, "绑定测试 B", system_prompt="提示词 B")
    session_id = _bind_session(client, first["id"], "绑定切换会话")
    assert _context_for(session_id).system_prompt == "提示词 A"

    resp = client.patch(f"/api/sessions/{session_id}", json={"preset_id": second["id"]})
    assert resp.status_code == 200, resp.text
    assert resp.json()["preset_id"] == second["id"]
    assert _context_for(session_id).system_prompt == "提示词 B"

    # 解绑后回退到全局激活 Preset
    resp = client.patch(f"/api/sessions/{session_id}", json={"preset_id": None})
    assert resp.status_code == 200, resp.text
    active = next(p for p in client.get("/api/presets").json() if p["is_active"])
    assert _context_for(session_id).system_prompt == active["system_prompt"]


def test_new_session_defaults_to_active_preset(client):
    """新建会话未指定 Preset 时绑定全局默认，不继承上一次使用过的预设。"""
    active = _create_preset(client, "默认标准模式")
    client.post(f"/api/presets/{active['id']}/activate")

    resp = client.post("/api/sessions", json={"title": "新会话"})
    assert resp.status_code == 201, resp.text
    assert resp.json()["preset_id"] == active["id"]

    explicit = _create_preset(client, "显式预设")
    resp = client.post("/api/sessions", json={"title": "显式会话", "preset_id": explicit["id"]})
    assert resp.status_code == 201, resp.text
    assert resp.json()["preset_id"] == explicit["id"]


def test_invalid_preset_binding_rejected(client):
    resp = client.post("/api/sessions", json={"title": "坏绑定", "preset_id": "not-exists"})
    assert resp.status_code == 400
    resp = client.post("/api/sessions", json={"title": "坏绑定 2"})
    session_id = resp.json()["id"]
    resp = client.patch(f"/api/sessions/{session_id}", json={"preset_id": "not-exists"})
    assert resp.status_code == 400


# ---------------------------------------------------------------- 删除与重名健壮性
def test_delete_preset_unbinds_sessions_and_promotes_fallback(client):
    from app.config import settings

    fallback = _create_preset(client, "删除回退 Preset")
    doomed = _create_preset(client, "删除目标 Preset", mcp_server_ids=[])
    client.post(f"/api/presets/{doomed['id']}/activate")
    session_id = _bind_session(client, doomed["id"], "删除解绑会话")

    patch_dir = Path(settings.patches_dir) / f"preset-{doomed['id']}"
    patch_dir.mkdir(parents=True, exist_ok=True)
    (patch_dir / "00-mcp-old.patch.yml").write_text("[]", encoding="utf-8")

    resp = client.delete(f"/api/presets/{doomed['id']}")
    assert resp.status_code == 204

    presets = client.get("/api/presets").json()
    assert all(p["id"] != doomed["id"] for p in presets)
    # 删除默认项后仍保证恰好一个默认项（自动提升最早的一条）
    assert sum(1 for p in presets if p["is_active"]) == 1
    assert not patch_dir.exists()
    assert client.get(f"/api/sessions/{session_id}").json()["preset_id"] is None


def test_update_preset_duplicate_name_returns_409(client):
    first = _create_preset(client, "重名测试 A")
    second = _create_preset(client, "重名测试 B")
    resp = client.put(
        f"/api/presets/{second['id']}",
        json={"name": first["name"], "description": "x", "system_prompt": "", "mode": "standard"},
    )
    assert resp.status_code == 409
    # 保持自身名字的更新仍成功
    resp = client.put(
        f"/api/presets/{second['id']}",
        json={"name": second["name"], "description": "更新", "system_prompt": "", "mode": "standard"},
    )
    assert resp.status_code == 200


# ---------------------------------------------------------------- 知识库绑定
def test_preset_kb_binding_persisted(client):
    """Preset 可绑定知识库，名称随绑定保存，解绑后置空。"""
    created = _create_preset(
        client, "知识库绑定预设", kb_dataset_id="ds-123", kb_dataset_name="运维知识库"
    )
    assert created["kb_dataset_id"] == "ds-123"
    assert created["kb_dataset_name"] == "运维知识库"

    row = next(p for p in client.get("/api/presets").json() if p["id"] == created["id"])
    assert row["kb_dataset_name"] == "运维知识库"

    resp = client.put(
        f"/api/presets/{created['id']}",
        json={
            "name": created["name"],
            "description": "解绑",
            "system_prompt": "",
            "mode": "standard",
            "kb_dataset_id": None,
        },
    )
    assert resp.status_code == 200
    assert resp.json()["kb_dataset_id"] is None


def test_context_carries_preset_kb_binding(client):
    """会话运行时上下文携带预设绑定的知识库，并在提示词中声明检索范围。"""
    preset = _create_preset(
        client, "上下文知识库预设", kb_dataset_id="ds-ctx", kb_dataset_name="运维知识库"
    )
    ctx = _context_for(_bind_session(client, preset["id"], "知识库上下文会话"))
    assert ctx.kb_dataset_id == "ds-ctx"
    assert ctx.kb_dataset_name == "运维知识库"
    assert "运维知识库" in ctx.system_prompt

    unbound = _create_preset(client, "未绑定知识库预设")
    ctx = _context_for(_bind_session(client, unbound["id"], "未绑定知识库会话"))
    assert ctx.kb_dataset_id is None
    assert "知识库范围" not in ctx.system_prompt


def test_preset_citation_toggle_persisted(client):
    """「输出来源引用」开关随预设持久化，默认开启。"""
    created = _create_preset(
        client, "来源引用默认预设", kb_dataset_id="ds-c", kb_dataset_name="运维知识库"
    )
    assert created["citation_enabled"] is True

    resp = client.put(
        f"/api/presets/{created['id']}",
        json={
            "name": created["name"],
            "description": "关闭来源引用",
            "system_prompt": "",
            "mode": "standard",
            "kb_dataset_id": "ds-c",
            "kb_dataset_name": "运维知识库",
            "citation_enabled": False,
        },
    )
    assert resp.status_code == 200
    assert resp.json()["citation_enabled"] is False
    row = next(p for p in client.get("/api/presets").json() if p["id"] == created["id"])
    assert row["citation_enabled"] is False


def test_context_citation_prompt_follows_preset_toggle(client):
    """关闭「输出来源引用」时不注入来源标注要求，检索范围声明保留。"""
    on = _create_preset(
        client, "来源引用开启预设", kb_dataset_id="ds-on", kb_dataset_name="运维知识库"
    )
    ctx = _context_for(_bind_session(client, on["id"], "来源引用开启会话"))
    assert ctx.citation_enabled is True
    assert "【来源标注】" in ctx.system_prompt
    assert "知识库范围" in ctx.system_prompt

    off = _create_preset(
        client,
        "来源引用关闭预设",
        kb_dataset_id="ds-off",
        kb_dataset_name="运维知识库",
        citation_enabled=False,
    )
    ctx = _context_for(_bind_session(client, off["id"], "来源引用关闭会话"))
    assert ctx.citation_enabled is False
    assert "【来源标注】" not in ctx.system_prompt
    assert "知识库范围" in ctx.system_prompt


def test_kb_search_requires_preset_binding():
    """未绑定知识库的预设调用 kb_search 必须被拒绝。"""
    from app.core import platform_capabilities as pc

    with pytest.raises(ValueError, match="未绑定知识库"):
        pc.kb_search({"question": "CPU 使用率"})


def test_kb_search_uses_bound_dataset(monkeypatch):
    """绑定后检索只作用于绑定的数据集，并截断超长片段。"""
    from types import SimpleNamespace

    from app.core import platform_capabilities as pc
    from app.core.capabilities.providers import platform_kb

    captured: dict = {}
    monkeypatch.setattr(
        platform_kb,
        "_kb_config",
        lambda db: SimpleNamespace(
            enabled=True,
            provider="ragflow",
            base_url="http://kb.local",
            api_key="k",
            top_k=5,
            score_threshold=0.2,
            timeout_s=10,
            dataset_id="global-ds",
            dataset_name="全局库",
        ),
    )

    def fake_search(cfg, question, top_k=5):
        captured.update(dataset_id=cfg["dataset_id"], question=question, top_k=top_k)
        return [{"content": "x" * 2000, "score": 0.9}]

    monkeypatch.setattr("app.core.knowledge_base.search", fake_search)

    with pc.kb_scope("bound-ds", "运维知识库"):
        hits = pc.kb_search({"question": "磁盘告警"})

    assert captured["dataset_id"] == "bound-ds"
    assert captured["question"] == "磁盘告警"
    # 来源标记：绑定库名 + 文档名，且原文片段被截断到 1500 字
    assert hits[0]["dataset"] == "运维知识库"
    assert hits[0]["citation"] == "知识库：运维知识库｜文档：未命名文档"
    assert hits[0]["content"] == f"【{hits[0]['citation']}】\n{'x' * 1500}"

    # 作用域结束后恢复为未绑定，避免跨运行串库
    with pytest.raises(ValueError, match="未绑定知识库"):
        pc.kb_search({"question": "再次检索"})


def test_kb_sources_merged_for_preview():
    """kb_search 工具结果按知识库/文档聚合，供消息落库与前端点击预览。"""
    import json

    from app.core.run_manager import _merge_kb_sources

    hits = [
        {
            "content": "【知识库：运维知识库｜文档：K8s 运维手册.pdf】\n部署前准备：节点\x01、网络、存储",
            "score": 0.91,
            "source": "K8s 运维手册.pdf",
            "dataset": "运维知识库",
            "citation": "知识库：运维知识库｜文档：K8s 运维手册.pdf",
        },
        {
            "content": "【知识库：运维知识库｜文档：K8s 运维手册.pdf】\n确认 kubectl 可用",
            "score": 0.83,
            "source": "K8s 运维手册.pdf",
            "dataset": "运维知识库",
            "citation": "知识库：运维知识库｜文档：K8s 运维手册.pdf",
        },
    ]

    collected: list[dict] = []
    _merge_kb_sources(collected, json.dumps(hits, ensure_ascii=False))

    assert len(collected) == 1
    item = collected[0]
    assert item["dataset"] == "运维知识库"
    assert item["source"] == "K8s 运维手册.pdf"
    assert item["citation"] == "知识库：运维知识库｜文档：K8s 运维手册.pdf"
    # 预览正文去掉来源前缀、清洗控制字符，并保留命中片段
    assert item["chunks"][0]["content"] == "部署前准备：节点 、网络、存储"
    assert item["chunks"][1]["score"] == 0.83

