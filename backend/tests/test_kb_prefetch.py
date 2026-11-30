"""知识库前置检索测试（WeKnora 式「先检索再回答」）。

预设绑定知识库后，Chat / Agent 模式都在生成前先检索并把命中片段注入系统提示词，
不依赖模型主动调用 kb_search 工具；命中来源随助手消息落库（kb_sources 块）。
"""
from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from test_chat import _collect_sse, _create_session

DOC = """# K8s 运维手册

## 集群架构
控制面组件包括 kube-apiserver、etcd、kube-scheduler 与 kube-controller-manager，
工作节点运行 kubelet 与 kube-proxy，网络方案推荐 Calico。
"""


def _create_kb(client, name: str) -> dict:
    resp = client.post(
        "/api/kb", json={"name": name, "description": "前置检索测试", "enabled": True}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _upload(client, kb_id: str, content: str) -> dict:
    resp = client.post(
        f"/api/kb/{kb_id}/documents",
        files={"file": ("k8s.md", content.encode("utf-8"), "text/markdown")},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _create_preset(client, kb: dict, name: str, citation: bool = True) -> dict:
    resp = client.post(
        "/api/presets",
        json={
            "name": name,
            "description": "前置检索测试",
            "mode": "aiops",
            "kb_dataset_id": f"own:{kb['id']}",
            "kb_dataset_name": f"[自有] {kb['name']}",
            "citation_enabled": citation,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------- 纯函数单测
def test_kb_context_prompt_with_citation():
    """开启来源引用：片段保留来源前缀，提示词要求标注来源。"""
    from app.core.run_manager import _kb_context_prompt

    hits = [
        {
            "content": "【知识库：运维库｜文档：K8s 手册】\n控制面组件包括 kube-apiserver。",
            "citation": "知识库：运维库｜文档：K8s 手册",
        }
    ]
    prompt = _kb_context_prompt(hits, citation=True)
    assert "【知识库检索】" in prompt
    assert "【知识库：运维库｜文档：K8s 手册】" in prompt
    assert "标注来源" in prompt


def test_kb_context_prompt_without_citation():
    """关闭来源引用：去掉片段来源前缀，并要求不标注出处。"""
    from app.core.run_manager import _kb_context_prompt

    hits = [
        {
            "content": "【知识库：运维库｜文档：K8s 手册】\n控制面组件包括 kube-apiserver。",
            "citation": "知识库：运维库｜文档：K8s 手册",
        }
    ]
    prompt = _kb_context_prompt(hits, citation=False)
    assert "【知识库：运维库｜文档：K8s 手册】" not in prompt
    assert "控制面组件" in prompt
    assert "不要标注知识库来源" in prompt


# ---------------------------------------------------------------- 进程内单测
def test_prefetch_kb_search_injects_hits(client):
    """前置检索：命中片段注入 system_prompt，并发出 kb/search 事件。"""
    from app.core.dsh_runtime import ModelParams, RuntimeContext
    from app.core.run_manager import _prefetch_kb_search
    from app.database import SessionLocal

    kb = _create_kb(client, "前置检索单测库")
    _upload(client, kb["id"], DOC)

    context = RuntimeContext(model_params=ModelParams(), system_prompt="你是运维助手。")
    context.kb_dataset_id = f"own:{kb['id']}"
    context.kb_dataset_name = f"[自有] {kb['name']}"
    context.citation_enabled = True

    events: list[tuple[str, dict]] = []
    emit = lambda etype, payload: events.append((etype, payload))  # noqa: E731 - 测试收集器
    with SessionLocal() as db:
        hits = asyncio.run(_prefetch_kb_search(db, context, "K8S架构有哪些组件", emit))

    assert hits, "应命中上传文档的切片"
    assert events[0][0] == "kb/search/start"
    assert events[-1][0] == "kb/search"
    assert events[-1][1]["total"] == len(hits)
    # 片段注入系统提示词，带来源标注要求
    assert "【知识库检索】" in context.system_prompt
    assert "你是运维助手。" in context.system_prompt
    assert "kube-apiserver" in context.system_prompt
    assert "标注来源" in context.system_prompt
    # 来源结构完整，可被 kb_sources 聚合落库
    assert hits[0]["citation"].startswith("知识库：")


def test_prefetch_kb_search_skipped_without_binding():
    """未绑定知识库时直接返回空，不发出检索事件。"""
    from app.core.dsh_runtime import ModelParams, RuntimeContext
    from app.core.run_manager import _prefetch_kb_search
    from app.database import SessionLocal

    context = RuntimeContext(model_params=ModelParams(), system_prompt="")
    events: list[tuple[str, dict]] = []
    emit = lambda etype, payload: events.append((etype, payload))  # noqa: E731 - 测试收集器
    with SessionLocal() as db:
        hits = asyncio.run(_prefetch_kb_search(db, context, "K8S架构", emit))
    assert hits == []
    assert events == []


# ---------------------------------------------------------------- 端到端
class _FakeLLMHandler(BaseHTTPRequestHandler):
    """OpenAI 兼容 SSE 假模型：回复固定文本，供端到端确定性验证。"""

    reply = "根据知识库片段整理的 K8S 架构回答。"

    def do_POST(self):  # noqa: N802 - http.server 约定
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        chunk = json.dumps({"choices": [{"delta": {"content": self.reply}}]}).encode()
        done = b"data: [DONE]\n"
        body = b"data: " + chunk + b"\n\n" + done
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # noqa: D102 - 静默测试日志
        pass


def _create_model(client, base_url: str, name: str = "前置检索测试模型") -> str:
    resp = client.post(
        "/api/models",
        json={
            "name": name,
            "provider": "custom",
            "model": "test-model",
            "base_url": base_url,
            "api_key": "sk-test",
        },
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["id"]


def test_chat_mode_with_bound_kb_prefetches(client):
    """端到端：Chat 模式 + 预设绑定知识库 → 前置检索事件 + 回答带来源落库。"""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeLLMHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        kb = _create_kb(client, "前置检索端到端库")
        _upload(client, kb["id"], DOC)
        preset = _create_preset(client, kb, "前置检索端到端预设")
        model_id = _create_model(client, f"http://127.0.0.1:{server.server_port}/v1")
        session_id = _create_session(client)
        resp = client.patch(
            f"/api/sessions/{session_id}",
            json={"preset_id": preset["id"], "model_config_id": model_id},
        )
        assert resp.status_code == 200, resp.text

        run = client.post(
            f"/api/chat/sessions/{session_id}/runs",
            data={"text": "K8S架构有哪些组件", "mode": "chat"},
        )
        assert run.status_code == 201, run.text
        events = _collect_sse(client, session_id, run.json()["run_id"])
        types = [e["event_type"] for e in events]

        # 前置检索发生在模型生成之前
        assert "kb/search/start" in types
        assert "kb/search" in types
        kb_event = next(e for e in events if e["event_type"] == "kb/search")
        assert kb_event["payload"]["total"] >= 1
        assert kb_event["payload"]["dataset"] == f"[自有] {kb['name']}"
        assert types[-1] == "run/end"

        # 助手消息带 kb_sources 来源块，可在前端渲染出处
        messages = client.get(f"/api/sessions/{session_id}/messages").json()
        assistant = next(m for m in messages if m["role"] == "assistant")
        kb_blocks = [b for b in assistant["content_blocks"] if b["type"] == "kb_sources"]
        assert kb_blocks, "助手消息应包含 kb_sources 来源块"
        items = kb_blocks[0]["items"]
        assert items and "k8s" in items[0]["source"]
        assert items[0]["dataset"] == f"[自有] {kb['name']}"
    finally:
        server.shutdown()
        thread.join(timeout=5)


def test_prefetch_without_hits_still_runs(client):
    """知识库没有相关内容时：不发命中，正常进入模型生成，不阻断对话。"""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeLLMHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        kb = _create_kb(client, "前置检索空库")
        preset = _create_preset(client, kb, "前置检索空库预设")
        model_id = _create_model(client, f"http://127.0.0.1:{server.server_port}/v1", "前置检索空库模型")
        session_id = _create_session(client)
        client.patch(
            f"/api/sessions/{session_id}",
            json={"preset_id": preset["id"], "model_config_id": model_id},
        )
        run = client.post(
            f"/api/chat/sessions/{session_id}/runs",
            data={"text": "完全无关的问题", "mode": "chat"},
        )
        assert run.status_code == 201, run.text
        events = _collect_sse(client, session_id, run.json()["run_id"])
        types = [e["event_type"] for e in events]
        assert "kb/search" in types
        assert next(e for e in events if e["event_type"] == "kb/search")["payload"]["total"] == 0
        # 检索为空不阻断对话，模型正常回答
        assert types[-1] == "run/end"
        messages = client.get(f"/api/sessions/{session_id}/messages").json()
        assistant = next(m for m in messages if m["role"] == "assistant")
        assert not [b for b in assistant["content_blocks"] if b["type"] == "kb_sources"]
    finally:
        server.shutdown()
        thread.join(timeout=5)
