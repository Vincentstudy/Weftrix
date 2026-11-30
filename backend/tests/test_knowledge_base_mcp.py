"""WeKnora MCP 端点适配测试：路径识别、候选地址、工具调用与解析。"""
from __future__ import annotations

import json

import httpx
import pytest

from app.core import knowledge_base as kb

MCP_URL = "https://mcp.example.com/mcp/00000000-0000-0000-0000-000000000000"
MCP_KEY = "mcp_example_token"


def test_detects_mcp_endpoint_by_path_or_token():
    assert kb._is_mcp_endpoint(MCP_URL, "any")
    assert kb._is_mcp_endpoint("http://host", MCP_KEY)
    assert not kb._is_mcp_endpoint("http://host/api/v1", "sk-normal")


def test_candidate_bases_keep_mcp_url_and_probe_weknora_first():
    assert kb._candidate_bases("weknora", MCP_URL) == [MCP_URL]
    assert kb._probe_order(MCP_URL) == ("weknora",)
    # 非 MCP 地址仍按 /api/v1 规范补全
    assert kb._candidate_bases("weknora", "http://host")[0] == "http://host/api/v1"


def test_mcp_datasets_parse_knowledge_bases(monkeypatch):
    def fake_tool(base, key, tool, arguments, timeout):
        assert (base, key, tool) == (MCP_URL, MCP_KEY, "list_knowledge_bases")
        return {
            "knowledge_bases": [
                {
                    "id": "2d4ae03c-c0e8-4caa-99c3-c97963746b36",
                    "name": "运维知识库",
                    "type": "document",
                    "capabilities": ["semantic", "keyword", "wiki"],
                }
            ],
            "total": 1,
        }

    monkeypatch.setattr(kb, "_mcp_tool", fake_tool)
    rows = kb._weknora_mcp_datasets(None, MCP_URL, MCP_KEY, 10)
    assert len(rows) == 1
    assert rows[0]["id"] == "2d4ae03c-c0e8-4caa-99c3-c97963746b36"
    assert rows[0]["name"] == "运维知识库"
    assert "document" in rows[0]["description"]


def test_mcp_search_passes_dataset_and_parses_hits(monkeypatch):
    captured: dict = {}

    def fake_tool(base, key, tool, arguments, timeout):
        captured.update(tool=tool, arguments=arguments)
        return {
            "mode": "hybrid",
            "results": [
                {
                    "chunk_id": "c1",
                    "content": "Pod CrashLoopBackOff 先看 logs --previous",
                    "score": 0.984,
                    "knowledge_title": "K8s 运维手册.pdf",
                },
                {"chunk_id": "c2", "content": "", "score": 0.5},
            ],
        }

    monkeypatch.setattr(kb, "_mcp_tool", fake_tool)
    hits = kb._weknora_mcp_search(None, MCP_URL, MCP_KEY, "kb-1", "Pod 崩溃怎么排查", 3, 10)
    assert captured["tool"] == "search_knowledge"
    assert captured["arguments"]["knowledge_base_ids"] == ["kb-1"]
    assert captured["arguments"]["limit"] == 3
    assert len(hits) == 1
    assert hits[0]["score"] == 0.984
    assert hits[0]["source"] == "K8s 运维手册.pdf"


def test_public_search_uses_mcp_when_url_is_mcp(monkeypatch):
    def fake_tool(base, key, tool, arguments, timeout):
        if tool == "list_knowledge_bases":
            return {"knowledge_bases": [{"id": "kb-1", "name": "运维知识库", "type": "document"}]}
        assert tool == "search_knowledge"
        return {
            "results": [
                {"content": "磁盘满先 df -h 再清 /var/log", "score": 0.91, "knowledge_title": "运维手册"},
                {"content": "低分片段", "score": 0.1, "knowledge_title": "其它"},
            ]
        }

    monkeypatch.setattr(kb, "_mcp_tool", fake_tool)
    cfg = {
        "provider": "auto",
        "base_url": MCP_URL,
        "api_key": MCP_KEY,
        "dataset_id": "kb-1",
        "dataset_name": "运维知识库",
        "top_k": 5,
        "score_threshold": 0.5,
    }
    hits = kb.search(cfg, "磁盘告警怎么处理")
    assert len(hits) == 1
    assert hits[0]["score"] == 0.91
    assert hits[0]["citation"] == "知识库：运维知识库｜文档：运维手册"


def test_mcp_tool_prefers_structured_content_and_raises_on_error(monkeypatch):
    calls: list[str] = []

    def fake_post(url, key, body, timeout):
        method = body["method"]
        calls.append(method)
        if method != "tools/call":
            return None
        return {"structuredContent": {"ok": True}, "content": [{"type": "text", "text": "{}"}]}

    monkeypatch.setattr(kb, "_mcp_post", fake_post)
    assert kb._mcp_tool(MCP_URL, MCP_KEY, "list_knowledge_bases", {}, 5) == {"ok": True}
    assert calls[:2] == ["initialize", "notifications/initialized"]

    def failing_post(url, key, body, timeout):
        if body["method"] != "tools/call":
            return None
        return {"isError": True, "content": [{"type": "text", "text": "token 无权限"}]}

    monkeypatch.setattr(kb, "_mcp_post", failing_post)
    with pytest.raises(kb.KnowledgeBaseError) as exc:
        kb._mcp_tool(MCP_URL, MCP_KEY, "search_knowledge", {}, 5)
    assert "token 无权限" in str(exc.value)


def test_mcp_tool_falls_back_to_text_json(monkeypatch):
    def fake_post(url, key, body, timeout):
        if body["method"] != "tools/call":
            return None
        return {"content": [{"type": "text", "text": json.dumps({"knowledge_bases": [], "total": 0})}]}

    monkeypatch.setattr(kb, "_mcp_post", fake_post)
    assert kb._mcp_tool(MCP_URL, MCP_KEY, "list_knowledge_bases", {}, 5)["total"] == 0


def test_mcp_post_auth_failure_is_readable(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "unauthorized: missing bearer token"})

    transport = httpx.MockTransport(handler)
    real_client = httpx.Client
    monkeypatch.setattr(
        kb.httpx, "Client", lambda **kwargs: real_client(transport=transport)
    )
    with pytest.raises(kb.KnowledgeBaseError) as exc:
        kb._mcp_post(MCP_URL, "wrong-key", {"jsonrpc": "2.0", "id": 1, "method": "initialize"}, 5)
    assert "鉴权失败" in str(exc.value)
