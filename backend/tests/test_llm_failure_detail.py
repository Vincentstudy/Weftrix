"""模型调用失败详情：应从 SDK turn/end 事件透出真实原因并给出对应提示。"""
from __future__ import annotations

from app.core.dsh_runtime import RunResult
from app.core.run_manager import _llm_error_hint, _llm_failure_detail

_CONTEXT_ERROR = (
    '400: {"message":"You passed 134145 input tokens and requested 128000 output tokens. '
    'However, the model\'s context length is only 262144 tokens, resulting in a maximum '
    'input length of 134144 tokens. (parameter=input_tokens, value=134145)"}'
)


def _result(events: list[dict]) -> RunResult:
    return RunResult(
        session_id="s", final_response="失败前的半截输出", finish_reason="error", events=events
    )


def test_extract_turn_end_failure_detail():
    result = _result(
        [
            {"type": "assistant/message", "data": {}},
            {
                "type": "turn/end",
                "data": {
                    "reason": {
                        "kind": "error",
                        "error": {
                            "code": "INVALID_REQUEST",
                            "status": 400,
                            "message": _CONTEXT_ERROR,
                        },
                    }
                },
            },
        ]
    )
    detail = _llm_failure_detail(result)
    assert detail.startswith("INVALID_REQUEST · 400")
    assert "input tokens" in detail
    hint = _llm_error_hint(detail)
    assert "上下文已超出" in hint


def test_extract_ignores_non_error_and_missing_payload():
    assert _llm_failure_detail(_result([])) == ""
    assert (
        _llm_failure_detail(
            _result([{"type": "turn/end", "data": {"reason": {"kind": "completed"}}}])
        )
        == ""
    )
    assert (
        _llm_failure_detail(
            _result([{"type": "turn/end", "data": {"reason": {"kind": "error"}}}])
        )
        == ""
    )


def test_error_hint_branches():
    assert "API Key" in _llm_error_hint("401 Unauthorized: invalid api key")
    assert "模型服务状态" in _llm_error_hint("MALFORMED_RESPONSE")
