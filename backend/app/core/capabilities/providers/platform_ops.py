"""平台运维洞察能力：Token 用量汇总。"""
from __future__ import annotations

from typing import Any

from ..registry import capability
from ._platform_shared import PLUGIN_OPS, SessionLocal, _params, _set_int


@capability(
    "usage_summary",
    kind="platform",
    title="Token 用量",
    plugin_key=PLUGIN_OPS,
    metadata={
        "description": "汇总 Token 用量：今日、区间总量、每日趋势、模型分布",
        "parameters": _params(
            {
                "days": {"type": "integer", "description": "统计天数，1-90，默认 14"},
                "tz_offset": {
                    "type": "integer",
                    "description": "时区偏移（分钟），取前端 getTimezoneOffset()，UTC+8 为 -480",
                },
            }
        ),
    },
)
def usage_summary(args: dict[str, Any]) -> dict[str, Any]:
    """Token 用量汇总（今日 / 区间 / 每日趋势 / 模型分布）。"""
    from ....api.usage import build_usage_stats
    from ....models import ChatSession, TraceEvent

    days = _set_int(args, "days", 14, 1, 90)
    tz_offset = _set_int(args, "tz_offset", 0, -840, 840)
    with SessionLocal() as db:
        events = (
            db.query(TraceEvent)
            .filter(TraceEvent.event_type == "turn/usage")
            .order_by(TraceEvent.id.desc())
            .limit(20000)
            .all()
        )
        session_ids = {e.session_id for e in events if e.session_id}
        titles: dict[str, str] = {}
        if session_ids:
            rows = (
                db.query(ChatSession.id, ChatSession.title)
                .filter(ChatSession.id.in_(session_ids))
                .all()
            )
            titles = {row[0]: row[1] for row in rows}
        return build_usage_stats(events, titles, days=days, tz_offset=tz_offset)
