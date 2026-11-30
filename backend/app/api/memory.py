"""记忆功能 API：全局开关 + 当前用户的记忆条目管理。

记忆按用户隔离（username）；开关为平台级单例，默认关闭。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..core import memory_service
from ..core.security import require_auth
from ..database import get_db
from ..schemas import MemoryConfigIn, MemoryConfigOut, MemoryItemIn, MemoryItemOut

router = APIRouter(prefix="/api/memory", tags=["memory"])


def _to_out(cfg) -> MemoryConfigOut:
    return MemoryConfigOut(
        enabled=cfg.enabled,
        auto_capture=cfg.auto_capture,
        inject_limit=cfg.inject_limit,
        updated_at=cfg.updated_at,
    )


@router.get("/config", response_model=MemoryConfigOut)
def get_config(db: Session = Depends(get_db)) -> MemoryConfigOut:
    return _to_out(memory_service.get_setting(db))


@router.put("/config", response_model=MemoryConfigOut)
def save_config(body: MemoryConfigIn, db: Session = Depends(get_db)) -> MemoryConfigOut:
    cfg = memory_service.update_setting(
        db,
        enabled=body.enabled,
        auto_capture=body.auto_capture,
        inject_limit=body.inject_limit,
    )
    return _to_out(cfg)


@router.get("/items", response_model=list[MemoryItemOut])
def list_items(
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> list[MemoryItemOut]:
    items = memory_service.list_items(db, username)
    return [MemoryItemOut.model_validate(item) for item in items]


@router.post("/items", response_model=MemoryItemOut, status_code=201)
def create_item(
    body: MemoryItemIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> MemoryItemOut:
    item = memory_service.add_item(
        db, username, body.content, category=body.category, source="manual"
    )
    if item is None:
        raise HTTPException(status_code=400, detail="内容为空或已存在相同记忆")
    return MemoryItemOut.model_validate(item)


@router.delete("/items/{item_id}")
def delete_item(
    item_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    if not memory_service.delete_item(db, username, item_id):
        raise HTTPException(status_code=404, detail="记忆不存在")
    return {"ok": True}


@router.delete("/items")
def clear_items(
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    return {"deleted": memory_service.clear_items(db, username)}
