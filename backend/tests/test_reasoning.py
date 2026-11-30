"""推理过程 + Preset 生效测试（针对真实 LLM 流式路径）。

用真实流式 SSE 的假 OpenAI 端点验证：
1. reasoning_content 增量被解析为 message/reasoning/delta 事件，并落库为 reasoning 块
2. Qwen3 模型请求携带 chat_template_kwargs.enable_thinking
3. 会话绑定的 Preset 以 system 消息下发给模型（真实生效）
"""
from __future__ import annotations

import base64
import json
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

FAKE_PORT = 18098
FAKE_BASE = f"http://127.0.0.1:{FAKE_PORT}/v1"

captured_requests: list[dict] = []
fake_app = FastAPI()


@fake_app.get("/v1/models")
def models() -> dict:
    return {"object": "list", "data": [{"id": "qwen3.8-27b", "object": "model"}]}


@fake_app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    body = await request.json()
    captured_requests.append(body)

    def gen():
        for piece in ["我先分析", "一下问题，", "再给出结论。"]:
            chunk = {"choices": [{"delta": {"reasoning_content": piece}}]}
            yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
        for piece in ["这是", "最终回答。"]:
            chunk = {"choices": [{"delta": {"content": piece}}]}
            yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
        yield f"data: {json.dumps({'choices': [{'delta': {}, 'finish_reason': 'stop'}]})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


@pytest.fixture(scope="module")
def fake_llm():
    server = uvicorn.Server(
        uvicorn.Config(fake_app, host="127.0.0.1", port=FAKE_PORT, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    time.sleep(1.5)
    yield FAKE_BASE
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture()
def qwen_config(client, fake_llm):
    """创建并激活指向假端点的 qwen3 配置，用例结束后恢复默认配置。"""
    resp = client.post(
        "/api/models",
        json={
            "name": "qwen-fake",
            "provider": "custom",
            "model": "qwen3.8-27b",
            "base_url": fake_llm,
            "api_key": "sk-fake",
        },
    )
    cfg = resp.json()
    client.post(f"/api/models/{cfg['id']}/activate")
    yield cfg
    client.delete(f"/api/models/{cfg['id']}")
    default = next(m for m in client.get("/api/models").json() if m["name"] == "default")
    client.post(f"/api/models/{default['id']}/activate")


def _stream(client, session_id: str, run_id: str, token: str) -> list[dict]:
    events = []
    with client.stream(
        "GET", f"/api/chat/sessions/{session_id}/runs/{run_id}/stream?token={token}"
    ) as resp:
        for line in resp.iter_lines():
            if not line.startswith("data: "):
                continue
            event = json.loads(line[6:])
            events.append(event)
            if event["event_type"] in ("run/end", "error"):
                break
    return events


def _token(client) -> str:
    return client.headers["Authorization"].split()[1]


def test_reasoning_streamed_and_persisted(client, qwen_config):
    captured_requests.clear()
    session_id = client.post("/api/sessions", json={"title": "推理测试"}).json()["id"]
    run = client.post(f"/api/chat/sessions/{session_id}/runs", data={"text": "请解释 TCP 三次握手"}).json()

    events = _stream(client, session_id, run["run_id"], _token(client))
    types = [e["event_type"] for e in events]

    # 推理增量事件与正文增量事件都应出现
    assert "message/reasoning/delta" in types
    assert "message/delta" in types

    reasoning_text = "".join(
        e["payload"]["text"] for e in events if e["event_type"] == "message/reasoning/delta"
    )
    assert reasoning_text == "我先分析一下问题，再给出结论。"

    final = events[-1]["payload"]
    assert final["finish_reason"] == "stop"
    assert final["final_response"] == "这是最终回答。"
    assert final["reasoning"] == reasoning_text

    # 落库：助手消息含 reasoning 块在前、text 块在后
    messages = client.get(f"/api/sessions/{session_id}/messages").json()
    assistant = messages[-1]
    assert [b["type"] for b in assistant["content_blocks"]] == ["reasoning", "text"]
    assert assistant["content_blocks"][0]["text"] == reasoning_text

    # Qwen3 请求需显式开启 thinking
    assert captured_requests[-1]["chat_template_kwargs"] == {"enable_thinking": True}

    # 轨迹页数据源包含推理事件
    traces = client.get(f"/api/traces/sessions/{session_id}").json()
    assert "message/reasoning/delta" in [t["event_type"] for t in traces]


def test_preset_applied_to_real_llm(client, qwen_config):
    """会话切换 Preset 后，system 消息必须携带其 system_prompt。"""
    marker = f"PRESET_LLM_MARKER_{int(time.time())}"
    preset_id = client.post(
        "/api/presets", json={"name": f"llm-preset-{marker}", "system_prompt": marker}
    ).json()["id"]

    session_id = client.post("/api/sessions", json={"title": "Preset 生效"}).json()["id"]

    # 通过 PATCH 绑定 Preset（模拟前端下拉即时切换）
    resp = client.patch(f"/api/sessions/{session_id}", json={"preset_id": preset_id})
    assert resp.status_code == 200
    assert resp.json()["preset_id"] == preset_id

    captured_requests.clear()
    run = client.post(f"/api/chat/sessions/{session_id}/runs", data={"text": "你好"}).json()
    _stream(client, session_id, run["run_id"], _token(client))

    body = captured_requests[-1]
    system_msgs = [m for m in body["messages"] if m["role"] == "system"]
    assert system_msgs, "未下发 system 消息，Preset 未生效"
    assert marker in system_msgs[0]["content"]


def test_session_preset_switch_takes_effect(client, qwen_config):
    """同一会话换 Preset：前一次用 A，切换到 B 后下一次请求必须用 B。"""
    a = client.post("/api/presets", json={"name": "preset-A", "system_prompt": "MARKER_A"}).json()["id"]
    b = client.post("/api/presets", json={"name": "preset-B", "system_prompt": "MARKER_B"}).json()["id"]
    session_id = client.post("/api/sessions", json={"title": "切换"}).json()["id"]
    client.patch(f"/api/sessions/{session_id}", json={"preset_id": a})

    captured_requests.clear()
    r1 = client.post(f"/api/chat/sessions/{session_id}/runs", data={"text": "第一次"}).json()
    _stream(client, session_id, r1["run_id"], _token(client))
    assert "MARKER_A" in captured_requests[-1]["messages"][0]["content"]

    client.patch(f"/api/sessions/{session_id}", json={"preset_id": b})
    r2 = client.post(f"/api/chat/sessions/{session_id}/runs", data={"text": "第二次"}).json()
    _stream(client, session_id, r2["run_id"], _token(client))
    assert "MARKER_B" in captured_requests[-1]["messages"][0]["content"]


def test_image_sent_as_multimodal_content(client, qwen_config):
    """上传图片必须以 OpenAI 多模态 image_url 块下发，而不是文本占位。"""
    captured_requests.clear()
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    session_id = client.post("/api/sessions", json={"title": "图片测试"}).json()["id"]
    run = client.post(
        f"/api/chat/sessions/{session_id}/runs",
        data={"text": "这张图片是什么颜色"},
        files={"images": ("red.png", png, "image/png")},
    ).json()
    _stream(client, session_id, run["run_id"], _token(client))

    user_msg = next(m for m in captured_requests[-1]["messages"] if m["role"] == "user")
    content = user_msg["content"]
    assert isinstance(content, list), "图片应使用多模态内容块下发"
    assert content[0] == {"type": "text", "text": "这张图片是什么颜色"}
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert "[图片#" not in json.dumps(content, ensure_ascii=False)
