"""SSE AIOps 契约：plan / reasoning / content / tool_start / tool_result / evidence / done。"""
from __future__ import annotations

import json

from conftest import BASE_URL


def _collect_aiops(client, session_id: str, run_id: str) -> list[dict]:
    events: list[dict] = []
    name = ""
    with client.stream(
        "GET",
        f"/api/chat/sessions/{session_id}/runs/{run_id}/stream",
        params={"format": "aiops"},
    ) as resp:
        assert resp.status_code == 200, resp.text
        for line in resp.iter_lines():
            if line.startswith("event: "):
                name = line[7:].strip()
            elif line.startswith("data: "):
                events.append({"event": name, "data": json.loads(line[6:])})
                if name == "done":
                    break
    return events


def _new_session(client, title: str) -> str:
    resp = client.post("/api/sessions", json={"title": title})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _ensure_platform_server(client) -> None:
    servers = client.get("/api/mcp/servers").json()
    if any(item["name"] == "platform" for item in servers):
        return
    resp = client.post(
        "/api/mcp/servers",
        json={"name": "platform", "transport": "streamable-http", "url": f"{BASE_URL}/platform/mcp"},
    )
    assert resp.status_code in (201, 409), resp.text


def test_aiops_format_basic_sequence(client):
    session_id = _new_session(client, "aiops SSE 基础")
    resp = client.post(f"/api/chat/sessions/{session_id}/runs", data={"text": "你好，AIOps"})
    assert resp.status_code == 201, resp.text
    run_id = resp.json()["run_id"]

    events = _collect_aiops(client, session_id, run_id)
    names = [e["event"] for e in events]

    assert "plan" in names
    assert "reasoning" in names
    assert "content" in names
    assert names[-1] == "done"

    plan = next(e["data"] for e in events if e["event"] == "plan")
    assert plan["provider"] == "deepseek-official"

    content = "".join(e["data"]["text"] for e in events if e["event"] == "content")
    assert "deepseek-official" in content

    done = events[-1]["data"]
    assert done["run_id"] == run_id
    assert done["finish_reason"] == "completed"

    # 默认 native 格式不受影响
    with client.stream(
        "GET", f"/api/chat/sessions/{session_id}/runs/{run_id}/stream"
    ) as resp:
        for line in resp.iter_lines():
            if line.startswith("data: "):
                first = json.loads(line[6:])
                assert "event_type" in first
                break


def test_aiops_format_tool_pairing(client):
    _ensure_platform_server(client)
    session_id = _new_session(client, "aiops SSE 工具")
    resp = client.post(
        f"/api/chat/sessions/{session_id}/runs",
        data={"text": "请调用 mcp__platform__platform_info 查看平台信息"},
    )
    assert resp.status_code == 201, resp.text
    run_id = resp.json()["run_id"]

    events = _collect_aiops(client, session_id, run_id)
    starts = [e for e in events if e["event"] == "tool_start"]
    results = [e for e in events if e["event"] == "tool_result"]
    evidence = [e for e in events if e["event"] == "evidence"]

    assert starts and results and evidence
    assert starts[0]["data"]["name"] == "mcp__platform__platform_info"
    assert starts[0]["data"]["id"] == results[0]["data"]["id"]
    assert results[0]["data"]["status"] == "success"
    assert evidence[0]["data"]["evidence_id"] == "E1"
    assert evidence[0]["data"]["tool"] == "mcp__platform__platform_info"
    assert events[-1]["event"] == "done"
