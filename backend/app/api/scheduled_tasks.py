"""定时任务 API：CRUD + 暂停/恢复 + 手动立即执行。"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..core.scheduled_tasks import compute_next_run, run_task
from ..core.security import require_auth
from ..database import get_db
from ..models import ScheduledTask
from ..schemas import ScheduledTaskIn, ScheduledTaskOut, ScheduledTaskRunOut

router = APIRouter(prefix="/api/scheduled-tasks", tags=["scheduled-tasks"])


def _get(db: Session, task_id: str) -> ScheduledTask:
    task = db.get(ScheduledTask, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="定时任务不存在")
    return task


def _model_data(body: ScheduledTaskIn) -> dict:
    """提交体转可写库的字典；还原被 PlainSerializer 字符串化的时间。"""
    data = body.model_dump()
    if isinstance(data.get("run_at"), str):
        data["run_at"] = datetime.fromisoformat(data["run_at"].replace("Z", "+00:00"))
    return data


def _apply(task: ScheduledTask, body: ScheduledTaskIn) -> None:
    for field, value in _model_data(body).items():
        setattr(task, field, value)
    task.next_run_at = compute_next_run(task) if task.enabled else None


@router.get("", response_model=list[ScheduledTaskOut])
def list_tasks(db: Session = Depends(get_db)) -> list[ScheduledTask]:
    return db.query(ScheduledTask).order_by(ScheduledTask.created_at.desc()).all()


@router.post("", response_model=ScheduledTaskOut, status_code=201)
def create_task(
    body: ScheduledTaskIn,
    db: Session = Depends(get_db),
    username: str = Depends(require_auth),
) -> ScheduledTask:
    if db.query(ScheduledTask).filter(ScheduledTask.name == body.name).first():
        raise HTTPException(status_code=409, detail=f"定时任务名已存在: {body.name}")
    task = ScheduledTask(**_model_data(body), created_by=username)
    db.add(task)
    db.flush()
    task.next_run_at = compute_next_run(task) if task.enabled else None
    db.commit()
    db.refresh(task)
    return task


@router.get("/{task_id}", response_model=ScheduledTaskOut)
def get_task(task_id: str, db: Session = Depends(get_db)) -> ScheduledTask:
    return _get(db, task_id)


@router.put("/{task_id}", response_model=ScheduledTaskOut)
def update_task(
    task_id: str, body: ScheduledTaskIn, db: Session = Depends(get_db)
) -> ScheduledTask:
    task = _get(db, task_id)
    conflict = (
        db.query(ScheduledTask)
        .filter(ScheduledTask.name == body.name, ScheduledTask.id != task_id)
        .first()
    )
    if conflict:
        raise HTTPException(status_code=409, detail=f"定时任务名已存在: {body.name}")
    _apply(task, body)
    db.commit()
    db.refresh(task)
    return task


@router.post("/{task_id}/toggle", response_model=ScheduledTaskOut)
def toggle_task(task_id: str, db: Session = Depends(get_db)) -> ScheduledTask:
    """暂停 / 恢复任务：恢复时按当前时间重新计算下一次执行时间。"""
    task = _get(db, task_id)
    task.enabled = not task.enabled
    task.next_run_at = compute_next_run(task) if task.enabled else None
    db.commit()
    db.refresh(task)
    return task


@router.post("/{task_id}/run", response_model=ScheduledTaskRunOut)
async def run_now(task_id: str, db: Session = Depends(get_db)) -> ScheduledTaskRunOut:
    _get(db, task_id)
    try:
        summary = await run_task(task_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="定时任务不存在") from None
    return ScheduledTaskRunOut(**summary)


@router.delete("/{task_id}", status_code=204)
def delete_task(task_id: str, db: Session = Depends(get_db)) -> None:
    db.delete(_get(db, task_id))
    db.commit()
