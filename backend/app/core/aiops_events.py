"""内部轨迹事件 → 运维外部 SSE 契约映射。

契约事件：plan / reasoning / content / tool_start / tool_result / evidence / done / error。
tool_start 与 tool_result 通过同一个 id（tool-N）配对，evidence_id 为 E1、E2……
"""
from __future__ import annotations

from typing import Any


class AIOpsEventMapper:
    def __init__(self) -> None:
        self.run_id: str = ""
        self._pending: dict[str, list[str]] = {}
        self._tool_seq = 0
        self._evidence_seq = 0

    def map(self, event: dict[str, Any]) -> list[dict[str, Any]]:
        etype = event.get("event_type")
        payload = event.get("payload") or {}

        if etype == "run/start":
            self.run_id = payload.get("run_id") or ""
            return []

        if etype == "turn/start":
            return [
                {
                    "event": "plan",
                    "data": {
                        "stage": "start",
                        "provider": payload.get("provider"),
                        "model": payload.get("model"),
                    },
                }
            ]

        if etype == "message/reasoning/delta":
            return [{"event": "reasoning", "data": {"text": payload.get("text", "")}}]

        if etype == "message/delta":
            return [{"event": "content", "data": {"text": payload.get("text", "")}}]

        if etype == "tool/call":
            self._tool_seq += 1
            step_id = f"tool-{self._tool_seq}"
            name = payload.get("tool") or payload.get("name") or "unknown"
            self._pending.setdefault(name, []).append(step_id)
            return [
                {
                    "event": "tool_start",
                    "data": {"id": step_id, "name": name, "detail": f"调用 {name}"},
                }
            ]

        if etype == "tool/result":
            name = payload.get("tool") or payload.get("name") or "unknown"
            queue = self._pending.get(name) or []
            step_id = queue.pop(0) if queue else f"tool-{self._tool_seq}"
            is_error = bool(payload.get("is_error"))
            result_text = str(payload.get("content") or "")
            self._evidence_seq += 1
            evidence_id = f"E{self._evidence_seq}"
            return [
                {
                    "event": "tool_result",
                    "data": {
                        "id": step_id,
                        "name": name,
                        "status": "error" if is_error else "success",
                        "result": result_text[:4000],
                    },
                },
                {
                    "event": "evidence",
                    "data": {
                        "evidence_id": evidence_id,
                        "source": "mcp",
                        "tool": name,
                        "confidence": 0.2 if is_error else 0.95,
                        "error": result_text if is_error else "",
                    },
                },
            ]

        if etype == "run/end":
            return [
                {
                    "event": "done",
                    "data": {
                        "run_id": self.run_id,
                        "finish_reason": payload.get("finish_reason"),
                    },
                }
            ]

        if etype == "error":
            return [{"event": "error", "data": {"message": payload.get("message") or str(payload)}}]

        return []
