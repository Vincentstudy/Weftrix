"""会话归档自动维护：按未活跃天数阈值归档过期会话。

活跃度判定：会话最后一条消息的 created_at；若无消息则回退到会话自身 created_at。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import ArchiveSetting, ChatSession, Message


def get_setting(db: Session) -> ArchiveSetting:
    cfg = db.get(ArchiveSetting, "default")
    if cfg is None:
        cfg = ArchiveSetting(id="default")
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def update_setting(db: Session, *, enabled: bool, inactive_days_threshold: int) -> ArchiveSetting:
    cfg = get_setting(db)
    cfg.enabled = enabled
    cfg.inactive_days_threshold = max(1, int(inactive_days_threshold))
    db.commit()
    db.refresh(cfg)
    return cfg


def _last_message_map(db: Session, session_ids: list[str]) -> dict[str, datetime]:
    """批量取每个 session 最后一条消息的时间，避免 N+1。"""
    if not session_ids:
        return {}
    rows = (
        db.query(Message.session_id, func.max(Message.created_at))
        .filter(Message.session_id.in_(session_ids))
        .group_by(Message.session_id)
        .all()
    )
    return {sid: ts for sid, ts in rows if ts is not None}


def _as_utc(dt: datetime) -> datetime:
    """DB 里 SQLite 会把 aware datetime 反序列化成 naive，统一按 UTC 处理。"""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def preview(db: Session, threshold_days: int | None = None) -> list[dict]:
    """返回所有会话（含已归档 + 未归档）的活跃度清单，供前端预览。"""
    cfg = get_setting(db)
    threshold = max(1, int(threshold_days if threshold_days is not None else cfg.inactive_days_threshold))

    sessions = db.query(ChatSession).all()
    last_map = _last_message_map(db, [s.id for s in sessions])
    now = datetime.now(timezone.utc)

    out: list[dict] = []
    for s in sessions:
        last_at = last_map.get(s.id) or s.created_at
        last_at_utc = _as_utc(last_at)
        inactive_days = max(0, (now - last_at_utc).days)
        will_archive = (not s.archived) and inactive_days >= threshold
        out.append(
            {
                "id": s.id,
                "title": s.title,
                "user_id": s.user_id,
                "archived": bool(s.archived),
                "created_at": s.created_at,
                "archived_at": s.archived_at,
                "last_message_at": last_map.get(s.id),
                "inactive_days": inactive_days,
                "will_archive": will_archive,
            }
        )
    # 未归档的按未活跃天数倒序（最久没动最可能被归档）；已归档的按归档时间倒序
    out.sort(
        key=lambda x: (
            x["archived"],  # False 在前
            -(x["archived_at"].timestamp() if x["archived_at"] else 0) if x["archived"] else -x["inactive_days"],
        )
    )
    return out


def run_auto_archive(db: Session, threshold_days: int | None = None) -> dict:
    """立即执行一次自动归档，返回统计信息。

    返回 {checked, archived_count, threshold_days, archived_ids}
    """
    cfg = get_setting(db)
    threshold = max(1, int(threshold_days if threshold_days is not None else cfg.inactive_days_threshold))
    cutoff = datetime.now(timezone.utc) - timedelta(days=threshold)

    sessions = db.query(ChatSession).filter(ChatSession.archived.is_(False)).all()
    last_map = _last_message_map(db, [s.id for s in sessions])

    now = datetime.now(timezone.utc)
    archived_ids: list[str] = []
    for s in sessions:
        last_at = last_map.get(s.id) or s.created_at
        if _as_utc(last_at) < cutoff:
            s.archived = True
            s.archived_at = now
            archived_ids.append(s.id)

    if archived_ids:
        db.commit()

    return {
        "checked": len(sessions),
        "archived_count": len(archived_ids),
        "threshold_days": threshold,
        "archived_ids": archived_ids,
    }
