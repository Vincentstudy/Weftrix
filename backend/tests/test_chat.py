"""聊天功能测试：文本 / 图片 / 附件 / SSE 流式 / 轨迹持久化。"""
from __future__ import annotations

import io
import json
import time

# 1x1 红色 PNG
PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d494844520000000100000001080600000"
    "01f15c4890000000d49444154789c626001000000ffff030000060005"
    "57bfabd40000000049454e44ae426082"
)


def _create_session(client, title="新会话") -> str:
    resp = client.post("/api/sessions", json={"title": title})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _text_of(message: dict) -> str:
    """取消息的正文块文本（助手消息可能含前置 reasoning 块）。"""
    return next(b["text"] for b in message["content_blocks"] if b["type"] == "text")


def _reasoning_of(message: dict) -> str:
    blocks = [b for b in message["content_blocks"] if b["type"] == "reasoning"]
    return blocks[0]["text"] if blocks else ""


def _collect_sse(client, session_id: str, run_id: str) -> list[dict]:
    """消费 SSE 直到 run/end 或 error。"""
    events = []
    with client.stream("GET", f"/api/chat/sessions/{session_id}/runs/{run_id}/stream") as resp:
        assert resp.status_code == 200
        for line in resp.iter_lines():
            if not line.startswith("data: "):
                continue
            event = json.loads(line[6:])
            events.append(event)
            if event["event_type"] in ("run/end", "error"):
                break
    return events


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["runtime_mode"] == "local"
    assert body["platform_mcp_url"] == "/platform/mcp"


def test_timestamps_carry_utc_offset(client):
    """SQLite 读出的 naive 时间需序列化为带 UTC 偏移的 ISO，前端才能换算本地时区。"""
    session_id = _create_session(client)
    session = client.get(f"/api/sessions/{session_id}").json()
    assert session["created_at"].endswith("+00:00")
    message = client.get(f"/api/sessions/{session_id}/messages").json()
    assert message == []


def test_chat_text_run_sse_and_traces(client):
    session_id = _create_session(client)

    resp = client.post(f"/api/chat/sessions/{session_id}/runs", data={"text": "你好，智能体"})
    assert resp.status_code == 201, resp.text
    run_id = resp.json()["run_id"]

    events = _collect_sse(client, session_id, run_id)
    types = [e["event_type"] for e in events]

    # 轨迹事件序列完整性
    assert types[0] == "run/start"
    assert "turn/start" in types
    assert "message/delta" in types
    assert "turn/end" in types
    assert types[-1] == "run/end"
    assert events[-1]["payload"]["finish_reason"] == "completed"
    # run/end 下发整轮回复耗时（毫秒），供前端展示
    assert isinstance(events[-1]["payload"]["duration_ms"], int)
    assert events[-1]["payload"]["duration_ms"] >= 0

    # seq 单调递增
    seqs = [e["seq"] for e in events]
    assert seqs == sorted(seqs)

    # 轨迹已持久化，可回放
    resp = client.get(f"/api/traces/sessions/{session_id}")
    assert resp.status_code == 200
    persisted = resp.json()
    assert len(persisted) == len(events)

    # run 列表接口
    resp = client.get(f"/api/traces/sessions/{session_id}/runs")
    assert any(r["run_id"] == run_id for r in resp.json())

    # 消息列表：用户 + 助手
    resp = client.get(f"/api/sessions/{session_id}/messages")
    messages = resp.json()
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert "你好，智能体" in messages[0]["content_blocks"][0]["text"]
    assert "deepseek-official" in _text_of(messages[1])
    # 本地运行时也输出真实执行步骤作为推理过程
    assert _reasoning_of(messages[1])
    # 助手消息持久化耗时；用户消息无耗时
    assert isinstance(messages[1]["duration_ms"], int) and messages[1]["duration_ms"] >= 0
    assert messages[0]["duration_ms"] is None

    # 会话自动命名
    resp = client.get(f"/api/sessions/{session_id}")
    assert resp.json()["title"] == "你好，智能体"


def test_chat_with_image(client):
    session_id = _create_session(client, "图片会话")
    resp = client.post(
        f"/api/chat/sessions/{session_id}/runs",
        data={"text": "描述这张图片"},
        files={"images": ("pixel.png", io.BytesIO(PNG_BYTES), "image/png")},
    )
    assert resp.status_code == 201, resp.text
    run_id = resp.json()["run_id"]
    events = _collect_sse(client, session_id, run_id)
    assert events[-1]["event_type"] == "run/end"

    # 用户消息包含轻量图片引用块（base64 不入库）
    messages = client.get(f"/api/sessions/{session_id}/messages").json()
    image_blocks = [b for b in messages[0]["content_blocks"] if b["type"] == "image"]
    assert len(image_blocks) == 1
    assert image_blocks[0]["mimeType"] == "image/png"
    assert "data" not in image_blocks[0]

    # 图片可经 /api/files 访问
    resp = client.get(f"/api/files/{image_blocks[0]['path']}")
    assert resp.status_code == 200
    assert resp.content == PNG_BYTES

    # 助手回复提及图片
    assert "image#1" in _text_of(messages[1])


def test_chat_with_attachment(client):
    session_id = _create_session(client, "附件会话")
    resp = client.post(
        f"/api/chat/sessions/{session_id}/runs",
        data={"text": "分析这个文件"},
        files={"attachments": ("report.txt", io.BytesIO(b"hello aiops"), "text/plain")},
    )
    assert resp.status_code == 201, resp.text
    run_id = resp.json()["run_id"]
    events = _collect_sse(client, session_id, run_id)
    assert events[-1]["event_type"] == "run/end"

    messages = client.get(f"/api/sessions/{session_id}/messages").json()
    file_blocks = [b for b in messages[0]["content_blocks"] if b["type"] == "file"]
    assert file_blocks and file_blocks[0]["name"] == "report.txt"
    assert "attachment" in _text_of(messages[1])


def test_chat_rejects_empty_input(client):
    session_id = _create_session(client)
    resp = client.post(f"/api/chat/sessions/{session_id}/runs", data={"text": "  "})
    assert resp.status_code == 400


def test_stream_unknown_run(client):
    session_id = _create_session(client)
    resp = client.get(f"/api/chat/sessions/{session_id}/runs/nonexistent/stream")
    assert resp.status_code == 404


def test_active_runs_marks_running_session(client):
    """侧边栏轮询接口：运行中的会话会被标记，结束后自动消失。"""
    from app.core.run_manager import RunState, run_manager

    session_id = _create_session(client, "推理标记")
    state = RunState(run_id="test-active-run", session_id=session_id)
    run_manager._runs[state.run_id] = state
    try:
        body = client.get("/api/chat/active-runs").json()
        assert any(item["session_id"] == session_id for item in body["sessions"])

        state.done = True
        body = client.get("/api/chat/active-runs").json()
        assert all(item["session_id"] != session_id for item in body["sessions"])
    finally:
        run_manager._runs.pop(state.run_id, None)


def test_active_runs_requires_auth(base_url):
    import httpx

    with httpx.Client(base_url=base_url) as anon:
        assert anon.get("/api/chat/active-runs").status_code == 401


def test_cancel_only_stops_target_session(client, monkeypatch):
    """多会话并发时停止指定会话：立即从「推理中」移除，另一会话不受影响。

    用慢速运行时模拟模型长时间推理（原来是 block 在 await 上，旧实现只在 chunk 间
    检查取消事件，停止按钮会长时间无效）。
    """
    import asyncio

    from app.core.local_runtime import LocalHarnessRuntime

    async def slow_stream(self, text, emit):
        emit("message/delta", {"text": "中断前的部分输出"})
        await asyncio.sleep(30)

    monkeypatch.setattr(LocalHarnessRuntime, "_stream_text", slow_stream)

    session_a = _create_session(client, "并发 A")
    session_b = _create_session(client, "并发 B")
    run_a = client.post(
        f"/api/chat/sessions/{session_a}/runs", data={"text": "长任务 A"}
    ).json()["run_id"]
    run_b = client.post(
        f"/api/chat/sessions/{session_b}/runs", data={"text": "长任务 B"}
    ).json()["run_id"]

    def active_session_ids() -> set[str]:
        return {
            item["session_id"]
            for item in client.get("/api/chat/active-runs").json()["sessions"]
        }

    deadline = time.time() + 10
    while time.time() < deadline and not {session_a, session_b} <= active_session_ids():
        time.sleep(0.05)
    assert {session_a, session_b} <= active_session_ids()

    # 携带其他会话 id 不能误停：run 必须属于该会话
    wrong = client.post(f"/api/chat/sessions/{session_b}/runs/{run_a}/cancel").json()
    assert wrong["ok"] is False
    assert session_a in active_session_ids()

    # 停止 A：立即消失，B 继续运行
    resp = client.post(f"/api/chat/sessions/{session_a}/runs/{run_a}/cancel")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True
    assert session_a not in active_session_ids()
    assert session_b in active_session_ids()

    # 中断前的部分回复已落库，切回会话仍能看到
    messages = client.get(f"/api/sessions/{session_a}/messages").json()
    assert any("中断前的部分输出" in json.dumps(m, ensure_ascii=False) for m in messages)
    # 终态事件已下发：SSE 订阅者不会挂住
    traces = client.get(f"/api/traces/sessions/{session_a}").json()
    assert any(
        event["event_type"] == "run/end"
        and event["payload"].get("finish_reason") == "interrupted"
        for event in traces
    )

    # 清理仍运行的 B
    assert client.post(
        f"/api/chat/sessions/{session_b}/runs/{run_b}/cancel"
    ).json()["ok"] is True
    assert session_b not in active_session_ids()
