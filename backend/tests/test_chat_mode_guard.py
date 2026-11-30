"""Chat 模式写任务识别：插件注册、能力协议、切换建议事件。"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from test_chat import _collect_sse, _create_session


def _fake_suggestion(text: str) -> dict:
    return {
        "reason": "需要保存报告文件",
        "category": "file_write",
        "text": text,
        "message": "这个任务需要写入文件或执行命令，Chat 模式只做对话、不会调用工具。要切换到 Agent 模式继续吗？",
    }


def test_chat_mode_guard_registered_as_plugin(client):
    """一切皆插件：写任务识别以内置插件 + 平台能力注册，可在插件管理中启停。"""
    plugins = client.get("/api/plugins").json()
    row = next(p for p in plugins if p["key"] == "chat-mode-guard")
    assert row["origin"] == "builtin"
    assert row["kind"] == "tool"
    assert row["tools"][0]["capability"] == "chat_mode_guard"


def test_chat_mode_guard_capability_protocol():
    """能力实现：OpenAI 兼容请求 + 只接受 JSON 判定结果。"""
    from app.core import platform_capabilities as pc

    captured: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - http.server 约定
            length = int(self.headers.get("Content-Length") or 0)
            captured.update(
                {
                    "path": self.path,
                    "auth": self.headers.get("Authorization"),
                    "body": json.loads(self.rfile.read(length) or b"{}"),
                }
            )
            content = json.dumps(
                {"needs_agent": True, "category": "file_write", "reason": "需要保存文件"}
            )
            payload = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):  # noqa: D102 - 静默测试日志
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = json.loads(
            pc.dispatch(
                "chat_mode_guard",
                {
                    "text": "把巡检结果保存成 report.md",
                    "model": "deepseek-chat",
                    "base_url": f"http://127.0.0.1:{server.server_port}/v1",
                    "api_key": "sk-test",
                },
            )
        )
    finally:
        server.shutdown()
        thread.join(timeout=5)

    assert result["needs_agent"] is True
    assert result["category"] == "file_write"
    assert captured["path"] == "/v1/chat/completions"
    assert captured["auth"] == "Bearer sk-test"
    assert captured["body"]["model"] == "deepseek-chat"
    assert captured["body"]["temperature"] == 0
    assert captured["body"]["messages"][0]["role"] == "system"

    # 缺少模型信息时不拦截，保证 Chat 正常问答
    fallback = json.loads(pc.dispatch("chat_mode_guard", {"text": "你好"}))
    assert fallback["needs_agent"] is False


def test_chat_mode_suggests_switch_without_running_tools(client, monkeypatch):
    """Chat 模式命中写任务：只给出切换建议，不进入模型正文生成。"""
    from app.core import chat_mode_guard

    async def fake_detect(db, context, text):
        assert context.mode == "chat"
        return _fake_suggestion(text)

    monkeypatch.setattr(chat_mode_guard, "detect_write_task", fake_detect)
    session_id = _create_session(client)
    resp = client.post(
        f"/api/chat/sessions/{session_id}/runs",
        data={"text": "帮我写一份巡检报告并保存到 report.md", "mode": "chat"},
    )
    assert resp.status_code == 201, resp.text
    events = _collect_sse(client, session_id, resp.json()["run_id"])
    types = [e["event_type"] for e in events]

    assert "mode/suggest" in types
    # 命中后不调用模型，也就没有 turn/start
    assert "turn/start" not in types
    assert types[-1] == "run/end"

    messages = client.get(f"/api/sessions/{session_id}/messages").json()
    assert [m["role"] for m in messages] == ["user", "assistant"]
    blocks = messages[1]["content_blocks"]
    assert blocks[0]["type"] == "mode_suggestion"
    assert blocks[0]["status"] == "pending"
    assert blocks[0]["reason"] == "需要保存报告文件"
    assert blocks[1]["type"] == "text"


def test_chat_mode_skip_guard_rerun_reuses_user_message(client, monkeypatch):
    """选择继续用 Chat / 切换 Agent 后重跑：跳过识别且不重复写入用户消息。"""
    from app.core import chat_mode_guard

    async def fake_detect(db, context, text):
        return _fake_suggestion(text)

    monkeypatch.setattr(chat_mode_guard, "detect_write_task", fake_detect)
    session_id = _create_session(client)
    text = "帮我写一份巡检报告并保存到 report.md"
    first = client.post(
        f"/api/chat/sessions/{session_id}/runs", data={"text": text, "mode": "chat"}
    )
    _collect_sse(client, session_id, first.json()["run_id"])

    # 用户选择「继续用 Chat」：skip_mode_guard 直接回答，skip_user_message 不重复落库
    second = client.post(
        f"/api/chat/sessions/{session_id}/runs",
        data={
            "text": text,
            "mode": "chat",
            "skip_user_message": "true",
            "skip_mode_guard": "true",
        },
    )
    assert second.status_code == 201, second.text
    events = _collect_sse(client, session_id, second.json()["run_id"])
    types = [e["event_type"] for e in events]
    assert "mode/suggest" not in types
    assert "turn/start" in types
    assert types[-1] == "run/end"

    messages = client.get(f"/api/sessions/{session_id}/messages").json()
    assert len([m for m in messages if m["role"] == "user"]) == 1
    # 新一轮助手消息没有建议卡片
    assert all(
        b["type"] != "mode_suggestion" for b in messages[-1]["content_blocks"]
    )


def test_chat_mode_guard_fails_open(client, monkeypatch):
    """识别失败（能力异常）时按纯对话继续，不打断用户。"""
    from app.core import chat_mode_guard

    async def broken_detect(db, context, text):
        return None

    monkeypatch.setattr(chat_mode_guard, "detect_write_task", broken_detect)
    session_id = _create_session(client)
    resp = client.post(
        f"/api/chat/sessions/{session_id}/runs",
        data={"text": "帮我写一份巡检报告并保存到 report.md", "mode": "chat"},
    )
    events = _collect_sse(client, session_id, resp.json()["run_id"])
    assert "mode/suggest" not in [e["event_type"] for e in events]
    assert "turn/start" in [e["event_type"] for e in events]


def test_chat_mode_forces_local_runtime():
    """Chat 模式强制本地运行时：dsh profile 自带 shell/写文件工具，不能靠提示词约束。"""
    from types import SimpleNamespace

    from app.core.dsh_runtime import DshRuntime

    class Ctx(SimpleNamespace):
        pass

    ctx = Ctx(mode="chat", model_params=SimpleNamespace(model="qwen3.8-27b"))
    assert DshRuntime(ctx)._select_mode() == "local"
    agent = Ctx(mode="agent", model_params=SimpleNamespace(model="qwen3.8-27b"))
    assert DshRuntime(agent)._select_mode() in ("sdk", "local")


def test_chat_mode_ignores_tool_directives(client, monkeypatch):
    """Chat 模式即便消息里出现工具指令也不执行，保证只读对话。"""
    from app.core import chat_mode_guard

    async def no_guard(db, context, text):
        return None

    monkeypatch.setattr(chat_mode_guard, "detect_write_task", no_guard)
    session_id = _create_session(client)
    resp = client.post(
        f"/api/chat/sessions/{session_id}/runs",
        data={
            "text": '帮我处理一下 mcp__fs__write_file{"path": "a.txt", "content": "x"}',
            "mode": "chat",
        },
    )
    assert resp.status_code == 201, resp.text
    events = _collect_sse(client, session_id, resp.json()["run_id"])
    types = [e["event_type"] for e in events]
    assert "tool/call" not in types
    assert "turn/start" in types


def test_text_models_exclude_embedding_and_rerank():
    """Auto 调度不能把嵌入/重排模型当聊天模型，否则每次对话都调用失败。"""
    from types import SimpleNamespace

    from app.core.model_router import _text_models

    models = [
        SimpleNamespace(id="m1", model="text-embedding-v3"),
        SimpleNamespace(id="m2", model="qwen3.7-text-rerank"),
        SimpleNamespace(id="m3", model="qwen3.8-27b"),
    ]
    assert [m.id for m in _text_models(models)] == ["m3"]
