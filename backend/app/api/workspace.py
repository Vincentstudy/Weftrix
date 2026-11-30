"""会话工作区 API：工作区绑定 / 目录浏览，以及 agent 产出文件的浏览、预览、下载、删除。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core.document_preview import build_preview
from ..core.security import assert_session, require_auth
from ..core.workspace_tools import (
    bind_workspace,
    browse_dirs,
    list_dir,
    read_file,
    remove_entry,
    resolve_member,
    summary,
    workspace_display,
)
from ..database import get_db
from ..models import ChatSession

router = APIRouter(prefix="/api/workspace", tags=["workspace"])


class BindWorkspaceIn(BaseModel):
    """绑定会话工作区：path 为平台工作区根目录下的相对路径，空值表示恢复默认。"""

    path: str | None = None


def _wrap(action):
    """把文件工具层的异常映射为 HTTP 错误码。"""
    try:
        return action()
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (NotADirectoryError, IsADirectoryError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/dirs")
def workspace_dirs(
    path: str = Query("", description="相对平台工作区根目录的目录路径"),
    username: str = Depends(require_auth),
) -> dict:
    """浏览平台工作区下的目录，供对话中的工作区选择器使用。"""
    return _wrap(lambda: browse_dirs(path))


@router.get("/sessions/{session_id}/workspace")
def get_session_workspace(
    session_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    session = assert_session(db, session_id, username)
    return {
        "workspace_dir": session.workspace_dir,
        "root": workspace_display(session_id, session.workspace_dir),
        "is_default": not session.workspace_dir,
    }


@router.post("/sessions/{session_id}/workspace")
def bind_session_workspace(
    session_id: str,
    body: BindWorkspaceIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """绑定会话工作区目录；path 为空时恢复默认会话目录。"""
    session = assert_session(db, session_id, username)
    if body.path:
        bound = _wrap(lambda: bind_workspace(body.path))
        session.workspace_dir = bound["workspace_dir"]
    else:
        session.workspace_dir = None
    db.commit()
    db.refresh(session)
    return {
        "workspace_dir": session.workspace_dir,
        "root": workspace_display(session_id, session.workspace_dir),
        "is_default": not session.workspace_dir,
    }


@router.get("/sessions/{session_id}/summary")
def workspace_summary(
    session_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    session = assert_session(db, session_id, username)
    return _wrap(lambda: summary(session_id, session.workspace_dir))


@router.get("/sessions/{session_id}/files")
def workspace_files(
    session_id: str,
    path: str = Query("", description="相对工作区根目录的目录路径"),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    session = assert_session(db, session_id, username)
    return _wrap(lambda: list_dir(session_id, path, session.workspace_dir))


@router.get("/sessions/{session_id}/file")
def workspace_file(
    session_id: str,
    path: str = Query(..., description="相对工作区根目录的文件路径"),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    session = assert_session(db, session_id, username)
    return _wrap(lambda: read_file(session_id, path, session.workspace_dir))


@router.get("/sessions/{session_id}/preview")
def workspace_preview(
    session_id: str,
    path: str = Query(..., description="相对工作区根目录的文件路径"),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """在线预览工作区文件：Word 返回 HTML，Excel 返回各 sheet 数据，文本返回原文。"""
    session = assert_session(db, session_id, username)
    _root, target = _wrap(lambda: resolve_member(session_id, path, session.workspace_dir))
    return _wrap(lambda: build_preview(target))


@router.get("/sessions/{session_id}/download")
def workspace_download(
    session_id: str,
    path: str = Query(..., description="相对工作区根目录的文件路径"),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> FileResponse:
    session = assert_session(db, session_id, username)
    _root, target = _wrap(lambda: resolve_member(session_id, path, session.workspace_dir))
    if not target.is_file():
        raise HTTPException(status_code=404, detail=f"文件不存在：{path}")
    return FileResponse(target, filename=target.name)


@router.delete("/sessions/{session_id}/file")
def workspace_delete(
    session_id: str,
    path: str = Query(..., description="相对工作区根目录的文件 / 目录路径"),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    session = assert_session(db, session_id, username)
    removed = _wrap(lambda: remove_entry(session_id, path, session.workspace_dir))
    return {"ok": True, **removed}
