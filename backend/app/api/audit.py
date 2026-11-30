"""系统审计 API：全平台用户功能使用记录的查询、统计与筛选。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AuditLog

router = APIRouter(prefix="/api/audit", tags=["audit"])


def _iso(value: datetime | None) -> str:
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _parse_time(raw: str) -> datetime | None:
    if not raw:
        return None
    try:
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value


def _log_out(item: AuditLog) -> dict:
    return {
        "id": item.id,
        "username": item.username,
        "module": item.module,
        "action": item.action,
        "method": item.method,
        "path": item.path,
        "query": item.query,
        "status_code": item.status_code,
        "duration_ms": item.duration_ms,
        "ip": item.ip,
        "user_agent": item.user_agent,
        "created_at": _iso(item.created_at),
    }


@router.get("/overview")
def audit_overview(db: Session = Depends(get_db)) -> dict:
    """审计总览：今日操作量、活跃用户、异常与模块/用户分布。"""
    now = datetime.now(timezone.utc)
    # 按服务器本地时区计算「今天」的起点，再转成 UTC 与库内时间比较
    local_midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    today = local_midnight.astimezone(timezone.utc)
    week_ago = now - timedelta(days=7)
    month_ago = now - timedelta(days=30)

    total_today = db.query(AuditLog).filter(AuditLog.created_at >= today).count()
    users_today = (
        db.query(func.count(func.distinct(AuditLog.username)))
        .filter(AuditLog.created_at >= today, AuditLog.username != "")
        .scalar()
        or 0
    )
    errors_today = (
        db.query(AuditLog)
        .filter(AuditLog.created_at >= today, AuditLog.status_code >= 400)
        .count()
    )
    total_all = db.query(AuditLog).count()

    module_rows = (
        db.query(AuditLog.module, func.count(AuditLog.id))
        .filter(AuditLog.created_at >= week_ago)
        .group_by(AuditLog.module)
        .order_by(func.count(AuditLog.id).desc())
        .limit(12)
        .all()
    )
    user_rows = (
        db.query(AuditLog.username, func.count(AuditLog.id))
        .filter(AuditLog.created_at >= month_ago, AuditLog.username != "")
        .group_by(AuditLog.username)
        .order_by(func.count(AuditLog.id).desc())
        .limit(30)
        .all()
    )
    return {
        "total_today": total_today,
        "users_today": users_today,
        "errors_today": errors_today,
        "total_all": total_all,
        "modules": [{"name": name, "count": count} for name, count in module_rows],
        "users": [{"name": name, "count": count} for name, count in user_rows],
        "generated_at": _iso(now),
    }


@router.get("/logs")
def list_logs(
    username: str = "",
    module: str = "",
    method: str = "",
    result: str = "",
    keyword: str = "",
    start: str = "",
    end: str = "",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict:
    """按用户 / 模块 / 结果 / 时间 / 关键字筛选审计记录。"""
    query = db.query(AuditLog)
    if username.strip():
        query = query.filter(AuditLog.username == username.strip())
    if module.strip():
        query = query.filter(AuditLog.module == module.strip())
    if method.strip():
        query = query.filter(AuditLog.method == method.strip().upper())
    if result == "success":
        query = query.filter(AuditLog.status_code < 400)
    elif result == "error":
        query = query.filter(AuditLog.status_code >= 400)

    started_at = _parse_time(start)
    ended_at = _parse_time(end)
    if started_at:
        query = query.filter(AuditLog.created_at >= started_at)
    if ended_at:
        query = query.filter(AuditLog.created_at <= ended_at)

    text = keyword.strip()
    if text:
        like = f"%{text}%"
        query = query.filter(
            or_(
                AuditLog.username.like(like),
                AuditLog.path.like(like),
                AuditLog.action.like(like),
                AuditLog.module.like(like),
                AuditLog.ip.like(like),
            )
        )

    total = query.count()
    rows = (
        query.order_by(AuditLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_log_out(item) for item in rows],
    }
