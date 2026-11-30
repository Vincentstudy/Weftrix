"""轨迹聚合逻辑测试：轮次分组、时长、工具调用统计与流式文本合并。"""
from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

from app.core.trajectory import build_trajectory


def _ev(seq: int, event_type: str, ts: datetime, payload: dict | None = None):
    return SimpleNamespace(
        seq=seq,
        event_type=event_type,
        payload=payload or {},
        created_at=ts,
        run_id="run-1",
        session_id="sess-1",
    )


def test_build_trajectory_groups_rounds_and_merges_deltas():
    t = datetime(2026, 1, 1, 10, 0, 0)
    events = [
        _ev(1, "run/start", t, {"input_preview": "查一下磁盘", "image_count": 1, "file_count": 0}),
        _ev(2, "turn/start", t + timedelta(milliseconds=20), {"provider": "vllm", "model": "qwen3.8-27b"}),
        _ev(3, "turn/round", t + timedelta(milliseconds=40), {"round": 1, "model": "qwen3.8-27b"}),
        _ev(4, "message/reasoning/delta", t + timedelta(milliseconds=200), {"text": "先看"}),
        _ev(5, "message/reasoning/delta", t + timedelta(milliseconds=400), {"text": "磁盘"}),
        _ev(6, "tool/call", t + timedelta(milliseconds=500), {"tool": "mcp__ops__df", "arguments": {"path": "/"}}),
        _ev(7, "tool/result", t + timedelta(milliseconds=1500), {"tool": "mcp__ops__df", "is_error": False, "content": "80%"}),
        _ev(8, "message/delta", t + timedelta(milliseconds=1600), {"text": "磁盘"}),
        _ev(9, "message/delta", t + timedelta(milliseconds=2000), {"text": "占用 80%"}),
        _ev(10, "turn/end", t + timedelta(milliseconds=2100), {"kind": "completed"}),
        _ev(11, "run/end", t + timedelta(milliseconds=2200), {"finish_reason": "completed"}),
    ]

    result = build_trajectory(events)

    assert result["round_count"] == 1
    assert result["tool_call_count"] == 1
    assert result["status"] == "completed"
    assert result["duration_ms"] == 2200
    assert result["input_preview"] == "查一下磁盘"
    assert result["image_count"] == 1

    steps = result["rounds"][0]["steps"]
    kinds = [s["kind"] for s in steps]
    assert kinds == [
        "input",
        "start",
        "llm",
        "reasoning",
        "tool_call",
        "tool_result",
        "answer",
        "turn_end",
        "run_end",
    ]
    reasoning = next(s for s in steps if s["kind"] == "reasoning")
    answer = next(s for s in steps if s["kind"] == "answer")
    assert reasoning["content"] == "先看磁盘"
    assert answer["content"] == "磁盘占用 80%"
    assert reasoning["duration_ms"] == 200
    assert answer["duration_ms"] == 400
    assert all("started_at" in s and isinstance(s["started_at"], str) for s in steps)


def test_build_trajectory_marks_running_without_run_end():
    t = datetime(2026, 1, 1, 10, 0, 0)
    events = [
        _ev(1, "run/start", t, {"input_preview": "hi"}),
        _ev(2, "turn/start", t + timedelta(milliseconds=10), {"model": "m"}),
        _ev(3, "turn/round", t + timedelta(milliseconds=20), {"round": 1}),
        _ev(4, "message/delta", t + timedelta(milliseconds=30), {"text": "部分输出"}),
    ]
    result = build_trajectory(events)
    assert result["status"] == "running"
    assert result["round_count"] == 1
    assert result["rounds"][0]["steps"][-1]["content"] == "部分输出"
