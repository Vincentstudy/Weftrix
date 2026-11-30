"""轨迹 API：按会话/run 查询持久化的轨迹事件，供轨迹回放页使用。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..core.trajectory import build_trajectory
from ..database import get_db
from ..models import TraceEvent
from ..schemas import TraceEventOut

router = APIRouter(prefix="/api/traces", tags=["traces"])


@router.get("/sessions/{session_id}", response_model=list[TraceEventOut])
def list_session_traces(
    session_id: str,
    run_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[TraceEvent]:
    query = db.query(TraceEvent).filter(TraceEvent.session_id == session_id)
    if run_id:
        query = query.filter(TraceEvent.run_id == run_id)
    return query.order_by(TraceEvent.id).all()


@router.get("/runs/{run_id}/trajectory")
def get_run_trajectory(run_id: str, db: Session = Depends(get_db)) -> dict:
    """单次运行的轨迹聚合：总时长、轮次、工具调用、按轮分组的步骤。"""
    events = (
        db.query(TraceEvent)
        .filter(TraceEvent.run_id == run_id)
        .order_by(TraceEvent.id)
        .all()
    )
    if not events:
        raise HTTPException(status_code=404, detail="该运行暂无轨迹")
    return build_trajectory(events)


@router.get("/sessions/{session_id}/runs")
def list_session_runs(session_id: str, db: Session = Depends(get_db)) -> list[dict]:
    """列出会话的全部 run（按开始时间倒序），供轨迹页选择与概览。"""
    events = (
        db.query(TraceEvent)
        .filter(TraceEvent.session_id == session_id)
        .order_by(TraceEvent.id)
        .all()
    )
    grouped: dict[str, list[TraceEvent]] = {}
    for event in events:
        grouped.setdefault(event.run_id, []).append(event)

    runs: list[dict] = []
    for run_id, run_events in grouped.items():
        detail = build_trajectory(run_events)
        runs.append(
            {
                "run_id": run_id,
                "started_at": detail["started_at"],
                "ended_at": detail["ended_at"],
                "duration_ms": detail["duration_ms"],
                "round_count": detail["round_count"],
                "tool_call_count": detail["tool_call_count"],
                "step_count": detail["step_count"],
                "status": detail["status"],
                "model": detail["model"],
                "finish_reason": detail["finish_reason"],
                "input_preview": detail["input_preview"],
            }
        )
    runs.sort(key=lambda item: item["started_at"] or "", reverse=True)
    return runs
