"""Token 用量统计 API：聚合轨迹中的 turn/usage 事件。

每次模型请求结束后运行时会上报一条 turn/usage（含 prompt/completion/total），
本模块按天 / 模型 / 会话聚合，供侧边栏用量卡片与详情弹窗展示。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import ChatSession, TraceEvent

router = APIRouter(prefix="/api/usage", tags=["usage"])

_RECENT_LIMIT = 20


def _empty() -> dict:
    return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "calls": 0}


def _add(bucket: dict, item: dict) -> None:
    bucket["prompt_tokens"] += item["prompt_tokens"]
    bucket["completion_tokens"] += item["completion_tokens"]
    bucket["total_tokens"] += item["total_tokens"]
    bucket["calls"] += item["calls"]


def _local_date(created_at: datetime, tz: timezone) -> date:
    """库里存的是 UTC（SQLite 取出后为 naive），统一按调用方时区折算到本地日期。"""
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return created_at.astimezone(tz).date()


def build_usage_stats(
    events: list,
    session_titles: dict[str, str],
    *,
    days: int,
    tz_offset: int,
    now: datetime | None = None,
) -> dict:
    """把 turn/usage 事件聚合成：今日 / 区间总量 / 每日趋势 / 模型分布 / 会话分布 / 最近调用。

    tz_offset 取前端 `new Date().getTimezoneOffset()`（UTC+8 为 -480）。
    """
    tz = timezone(timedelta(minutes=-tz_offset))
    base = now or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    now_local = base.astimezone(tz)
    today = now_local.date()
    start = today - timedelta(days=days - 1)

    by_day: dict[date, dict] = {start + timedelta(days=i): _empty() for i in range(days)}
    by_model: dict[str, dict] = {}
    by_session: dict[str, dict] = {}
    total = _empty()
    recent: list[dict] = []
    # 事件按 id 倒序传入：最近调用在前
    for event in events:
        payload = event.payload or {}
        prompt_tokens = int(payload.get("prompt_tokens") or 0)
        completion_tokens = int(payload.get("completion_tokens") or 0)
        total_tokens = int(payload.get("total_tokens") or 0) or prompt_tokens + completion_tokens
        if not total_tokens:
            continue
        item = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "calls": 1,
        }
        day = _local_date(event.created_at, tz)
        model = str(payload.get("model") or "未知模型")
        session_id = getattr(event, "session_id", "") or ""
        title = session_titles.get(session_id) or (session_id[:8] or "未知会话")

        _add(total, item)
        _add(by_model.setdefault(model, {"model": model, **_empty()}), item)
        _add(
            by_session.setdefault(session_id, {"session_id": session_id, "title": title, **_empty()}),
            item,
        )
        if day in by_day:
            _add(by_day[day], item)
        if len(recent) < _RECENT_LIMIT:
            recent.append(
                {
                    "time": (
                        event.created_at.replace(tzinfo=timezone.utc)
                        if event.created_at.tzinfo is None
                        else event.created_at
                    )
                    .astimezone(tz)
                    .isoformat(timespec="seconds"),
                    "model": model,
                    "session_id": session_id,
                    "session_title": title,
                    "run_id": getattr(event, "run_id", ""),
                    **item,
                }
            )

    def _desc(rows: list[dict]) -> list[dict]:
        return sorted(rows, key=lambda r: r["total_tokens"], reverse=True)

    return {
        "updated_at": now_local.isoformat(timespec="seconds"),
        "range_days": days,
        "today": {"date": today.isoformat(), **by_day[today]},
        "total": total,
        "by_day": [{"date": d.isoformat(), **v} for d, v in sorted(by_day.items())],
        "by_model": _desc(list(by_model.values())),
        "by_session": _desc(list(by_session.values()))[:8],
        "recent": recent,
    }


@router.get("/stats")
def usage_stats(
    days: int = Query(default=14, ge=1, le=90),
    tz_offset: int = Query(default=0, ge=-840, le=840, description="时区偏移，取 getTimezoneOffset()"),
    db: Session = Depends(get_db),
) -> dict:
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
