"""轨迹整理：把持久化的事件流聚合成「轮次 + 步骤」结构，供轨迹页清晰回放。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

_MAX_TEXT = 6000

_DELTA_KINDS = {"message/delta": "answer", "message/reasoning/delta": "reasoning"}


def _ms(start: datetime, end: datetime) -> int:
    return max(0, int((end - start).total_seconds() * 1000))


def _clip(text: str, limit: int = _MAX_TEXT) -> tuple[str, bool]:
    text = text or ""
    if len(text) <= limit:
        return text, False
    return text[:limit] + "\n…（已截断）", True


def _new_round(rounds: list[dict], ts: datetime) -> dict:
    round_ = {
        "index": len(rounds) + 1,
        "started_at": ts,
        "ended_at": ts,
        "model": "",
        "steps": [],
    }
    rounds.append(round_)
    return round_


def build_trajectory(events: list[Any]) -> dict[str, Any]:
    """events 为按 seq/id 升序的 TraceEvent 列表。"""
    if not events:
        return {
            "run_id": "",
            "session_id": "",
            "started_at": None,
            "ended_at": None,
            "duration_ms": 0,
            "model": "",
            "finish_reason": "",
            "status": "empty",
            "round_count": 0,
            "tool_call_count": 0,
            "step_count": 0,
            "error_count": 0,
            "input_preview": "",
            "image_count": 0,
            "file_count": 0,
            "rounds": [],
        }

    first, last = events[0], events[-1]
    rounds: list[dict] = []
    current: dict | None = None
    open_delta: dict | None = None  # {"kind": ..., "step": ...}
    model = ""
    finish_reason = ""
    errors = 0
    input_preview = ""
    image_count = 0
    file_count = 0

    def close_delta() -> None:
        nonlocal open_delta
        open_delta = None

    def ensure_round(ts: datetime) -> dict:
        nonlocal current
        if current is None:
            current = _new_round(rounds, ts)
        current["ended_at"] = ts
        return current

    def add_step(ts: datetime, **step: Any) -> dict:
        round_ = ensure_round(ts)
        item = {"started_at": ts, "ended_at": ts, **step}
        round_["steps"].append(item)
        return item

    for ev in events:
        et: str = ev.event_type
        payload: dict = ev.payload or {}
        ts: datetime = ev.created_at

        if et in _DELTA_KINDS:
            kind = _DELTA_KINDS[et]
            text = str(payload.get("text") or "")
            if open_delta and open_delta["kind"] == kind:
                step = open_delta["step"]
                step["_parts"].append(text)
                step["ended_at"] = ts
                ensure_round(ts)
            else:
                close_delta()
                step = add_step(
                    ts,
                    kind=kind,
                    seq=ev.seq,
                    title="模型思考" if kind == "reasoning" else "模型输出",
                    status="streaming",
                    _parts=[text],
                )
                open_delta = {"kind": kind, "step": step}
            continue

        close_delta()

        if et == "run/start":
            current = _new_round(rounds, ts)
            input_preview = str(payload.get("input_preview") or "")
            image_count = int(payload.get("image_count") or 0)
            file_count = int(payload.get("file_count") or 0)
            add_step(
                ts,
                kind="input",
                seq=ev.seq,
                title="用户输入",
                status="done",
                content=input_preview,
                meta={
                    "image_count": image_count,
                    "file_count": file_count,
                    "run_id": payload.get("run_id", ""),
                },
            )
        elif et == "turn/start":
            model = str(payload.get("model") or payload.get("provider") or model)
            add_step(
                ts,
                kind="start",
                seq=ev.seq,
                title="开始生成",
                status="done",
                content="",
                meta={"provider": payload.get("provider", ""), "model": payload.get("model", "")},
            )
        elif et == "turn/round":
            has_model_steps = current is not None and any(
                s["kind"] in ("llm", "answer", "reasoning", "tool_call", "tool_result")
                for s in current["steps"]
            )
            if current is None or has_model_steps:
                current = _new_round(rounds, ts)
            model = str(payload.get("model") or model)
            current["model"] = model
            add_step(
                ts,
                kind="llm",
                seq=ev.seq,
                title=f"模型请求 · 第 {payload.get('round', current['index'])} 轮",
                status="done",
                content="",
                meta={"round": payload.get("round", current["index"]), "final": payload.get("final", False)},
            )
        elif et == "tool/call":
            add_step(
                ts,
                kind="tool_call",
                seq=ev.seq,
                title=f"调用工具 · {payload.get('tool', '未知')}",
                status="pending",
                content=str(payload.get("arguments") or ""),
                meta={"tool": payload.get("tool", "")},
            )
        elif et == "tool/result":
            add_step(
                ts,
                kind="tool_result",
                seq=ev.seq,
                title=f"工具返回 · {payload.get('tool', '未知')}",
                status="error" if payload.get("is_error") else "done",
                content=str(payload.get("content") or ""),
                meta={"tool": payload.get("tool", "")},
            )
        elif et == "turn/end":
            finish_reason = finish_reason or str(payload.get("kind") or "")
            add_step(
                ts,
                kind="turn_end",
                seq=ev.seq,
                title="本轮结束",
                status="done",
                content="",
                meta={"kind": payload.get("kind", "")},
            )
        elif et == "run/end":
            finish_reason = str(payload.get("finish_reason") or finish_reason)
            add_step(
                ts,
                kind="run_end",
                seq=ev.seq,
                title="运行结束",
                status="done",
                content="",
                meta={"finish_reason": finish_reason},
            )
        elif et == "error":
            errors += 1
            add_step(
                ts,
                kind="error",
                seq=ev.seq,
                title="执行错误",
                status="error",
                content=str(payload.get("message") or ""),
                meta={},
            )
        elif et == "message/reset":
            add_step(
                ts,
                kind="reset",
                seq=ev.seq,
                title="输出回退",
                status="done",
                content="",
                meta={},
            )
        else:
            # 未知事件保留为普通步骤，避免轨迹丢信息
            add_step(
                ts,
                kind="other",
                seq=ev.seq,
                title=et,
                status="done",
                content="" if not payload else str(payload),
                meta={},
            )

    # ---- 收尾：计算时长、合并文本、统计 ----
    def finish_step(step: dict, end_ts: datetime) -> dict:
        kind = step["kind"]
        if kind in ("answer", "reasoning"):
            step["duration_ms"] = _ms(step["started_at"], step["ended_at"])
            text = "".join(step.pop("_parts", []))
        else:
            step["duration_ms"] = _ms(step["started_at"], end_ts)
            text = str(step.get("content") or "")
        clipped, truncated = _clip(text)
        step["content"] = clipped
        step["content_truncated"] = truncated
        step["started_at"] = step["started_at"].isoformat()
        step.pop("ended_at", None)
        return step

    tool_calls = 0
    step_count = 0
    ended = False
    for idx, round_ in enumerate(rounds):
        steps = round_["steps"]
        round_end = rounds[idx + 1]["started_at"] if idx + 1 < len(rounds) else last.created_at
        for i, step in enumerate(steps):
            end_ts = steps[i + 1]["started_at"] if i + 1 < len(steps) else round_end
            finish_step(step, end_ts)
            if step["kind"] == "tool_call":
                tool_calls += 1
            if step["kind"] in ("run_end", "error"):
                ended = True
            if step["kind"] not in ("input", "start"):
                step_count += 1
        round_["ended_at"] = round_end
        round_["duration_ms"] = _ms(round_["started_at"], round_end)
        round_["started_at"] = round_["started_at"].isoformat()
        round_["ended_at"] = round_["ended_at"].isoformat()
        round_["tool_calls"] = sum(1 for s in steps if s["kind"] == "tool_call")
        round_["step_count"] = len(steps)
        if not round_["model"]:
            round_["model"] = model

    if ended:
        for round_ in rounds:
            for step in round_["steps"]:
                if step["status"] == "streaming":
                    step["status"] = "done"

    if errors:
        status = "error"
    elif ended:
        status = "completed"
    else:
        status = "running"
    return {
        "run_id": first.run_id,
        "session_id": first.session_id,
        "started_at": first.created_at.isoformat(),
        "ended_at": last.created_at.isoformat(),
        "duration_ms": _ms(first.created_at, last.created_at),
        "model": model,
        "finish_reason": finish_reason,
        "status": status,
        "round_count": len(rounds),
        "tool_call_count": tool_calls,
        "step_count": step_count,
        "error_count": errors,
        "input_preview": input_preview,
        "image_count": image_count,
        "file_count": file_count,
        "rounds": rounds,
    }
