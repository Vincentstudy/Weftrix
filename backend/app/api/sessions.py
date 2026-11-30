"""会话与消息 API（按登录用户隔离）。"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..config import settings
from ..core import archive as archive_core
from ..core.document_preview import build_preview
from ..core.security import assert_session, require_auth
from ..database import get_db
from ..models import AgentTeamRun, ChatSession, Message, Preset
from ..schemas import (
    ArchiveConfigIn,
    ArchiveConfigOut,
    ArchivePreviewItem,
    ArchiveRunOut,
    MessageOut,
    SessionIn,
    SessionOut,
    SessionPatch,
)

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


def _ensure_preset_exists(db: Session, preset_id: str | None) -> None:
    """会话只能绑定真实存在的 Preset，避免绑定失效后静默回退造成困惑。"""
    if preset_id and db.get(Preset, preset_id) is None:
        raise HTTPException(status_code=400, detail="Preset 不存在")


def _default_preset_id(db: Session) -> str | None:
    """全局激活的 Preset（默认「标准模式」），新会话未显式指定时使用。"""
    preset = (
        db.query(Preset)
        .filter(Preset.is_active.is_(True))
        .order_by(Preset.created_at.asc())
        .first()
    )
    return preset.id if preset else None


@router.get("", response_model=list[SessionOut])
def list_sessions(
    archived: bool | None = Query(None, description="true 只看已归档；false/省略只看未归档"),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> list[ChatSession]:
    query = db.query(ChatSession)
    if username != "admin":
        cond = (ChatSession.user_id == username) | (ChatSession.user_id.is_(None))
        query = query.filter(cond)
    # 默认不返回已归档会话：归档后从侧边栏与历史列表隐藏
    query = query.filter(ChatSession.archived.is_(bool(archived)))
    if archived:
        return query.order_by(ChatSession.archived_at.desc(), ChatSession.created_at.desc()).all()
    return query.order_by(ChatSession.pinned.desc(), ChatSession.created_at.desc()).all()


@router.post("", response_model=SessionOut, status_code=201)
def create_session(
    body: SessionIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> ChatSession:
    data = body.model_dump()
    # 未显式指定模型时默认使用智能调度 Auto（__auto__），让后端调度器按需选模
    if data.get("model_config_id") is None:
        data["model_config_id"] = "__auto__"
    # 新会话不继承上一次使用过的 Preset，未指定时统一绑定全局默认（标准模式）
    if data.get("preset_id") is None:
        data["preset_id"] = _default_preset_id(db)
    _ensure_preset_exists(db, data.get("preset_id"))
    session = ChatSession(**data, user_id=username)
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


# ---------- 归档自动维护 ----------
# 注意：这些路由必须注册在 /{session_id} 之前，否则会被动态段吞掉

@router.get("/archive-config", response_model=ArchiveConfigOut)
def get_archive_config(db: Session = Depends(get_db)) -> ArchiveConfigOut:
    return ArchiveConfigOut.model_validate(archive_core.get_setting(db))


@router.put("/archive-config", response_model=ArchiveConfigOut)
def save_archive_config(
    body: ArchiveConfigIn,
    db: Session = Depends(get_db),
) -> ArchiveConfigOut:
    cfg = archive_core.update_setting(
        db, enabled=body.enabled, inactive_days_threshold=body.inactive_days_threshold
    )
    return ArchiveConfigOut.model_validate(cfg)


@router.get("/archive-preview", response_model=list[ArchivePreviewItem])
def archive_preview(
    threshold: int | None = Query(None, ge=1, le=3650, description="可选：临时覆盖阈值做预览"),
    db: Session = Depends(get_db),
) -> list[dict]:
    return archive_core.preview(db, threshold)


@router.post("/archive-run", response_model=ArchiveRunOut)
def archive_run_now(
    body: ArchiveConfigIn | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """立即执行一次自动归档。body 可携带临时阈值；否则用库中配置。"""
    threshold = body.inactive_days_threshold if body else None
    return archive_core.run_auto_archive(db, threshold)


@router.get("/{session_id}", response_model=SessionOut)
def get_session(
    session_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> ChatSession:
    return assert_session(db, session_id, username)


@router.patch("/{session_id}", response_model=SessionOut)
def patch_session(
    session_id: str,
    body: SessionPatch,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> ChatSession:
    session = assert_session(db, session_id, username)
    data = body.model_dump(exclude_unset=True)
    if "preset_id" in data:
        _ensure_preset_exists(db, data["preset_id"])
    if "archived" in data:
        # 归档时记录时间，恢复时清空
        session.archived_at = datetime.now(timezone.utc) if data["archived"] else None
    for field, value in data.items():
        setattr(session, field, value)
    db.commit()
    db.refresh(session)
    return session


@router.delete("/{session_id}", status_code=204)
def delete_session(
    session_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> None:
    session = assert_session(db, session_id, username)
    # 团队快照按 session_id 关联、无外键，需要随之清理，避免看板出现打不开的孤儿记录
    db.query(AgentTeamRun).filter(AgentTeamRun.session_id == session_id).delete(
        synchronize_session=False
    )
    db.delete(session)
    db.commit()


@router.get("/{session_id}/messages", response_model=list[MessageOut])
def list_messages(
    session_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> list[Message]:
    assert_session(db, session_id, username)
    return db.query(Message).filter(Message.session_id == session_id).order_by(Message.created_at).all()


@router.get("/{session_id}/attachment-preview")
def preview_attachment(
    session_id: str,
    path: str = Query(..., description="附件相对路径：<session_id>/<存储文件名>"),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """预览用户上传的附件：PDF 返回静态地址，其余交给通用文档预览。"""
    assert_session(db, session_id, username)
    root = (settings.attachments_dir / session_id).resolve()
    target = (root / Path(path).name).resolve()
    # 只允许读取该会话目录下的直接文件，防路径穿越
    if target.parent != root or not target.is_file():
        raise HTTPException(status_code=404, detail="附件不存在或已被清理")

    name = target.name
    size = target.stat().st_size
    if target.suffix.lower() == ".pdf":
        # PDF 交给浏览器内置阅读器，用静态地址内嵌
        return {
            "kind": "pdf",
            "name": name,
            "size": size,
            "url": f"/api/files/{quote(session_id)}/{quote(name)}",
        }
    return build_preview(target)
