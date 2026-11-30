"""技能 API：CRUD、启停与技能包上传。

技能本体独立管理；是否在对话中生效由 Preset.skill_ids 决定，
因此删除技能时必须同步从所有预设中解绑，避免留下失效引用。
"""
from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..core.security import require_auth
from ..core.skill_package import (
    SkillPackageError,
    package_path,
    parse_skill_package,
    remove_skill_package,
    write_skill_package,
)
from ..database import get_db
from ..models import Preset, Skill
from ..schemas import SkillIn, SkillOut

router = APIRouter(prefix="/api/skills", tags=["skills"])


def _get(db: Session, skill_id: str) -> Skill:
    skill = db.get(Skill, skill_id)
    if skill is None:
        raise HTTPException(status_code=404, detail="技能不存在")
    return skill


def _ensure_name_free(db: Session, name: str, exclude_id: str | None = None) -> None:
    query = db.query(Skill).filter(Skill.name == name)
    if exclude_id:
        query = query.filter(Skill.id != exclude_id)
    if query.first():
        raise HTTPException(status_code=409, detail=f"技能名已存在: {name}")


def _bound_counts(db: Session) -> dict[str, int]:
    """统计每个技能被多少 Agent（预设）绑定。"""
    counts: dict[str, int] = {}
    for (skill_ids,) in db.query(Preset.skill_ids).all():
        for skill_id in skill_ids or []:
            counts[skill_id] = counts.get(skill_id, 0) + 1
    return counts


def _with_bounds(db: Session, skill: Skill) -> Skill:
    # 仅作为响应字段，不落库（bound_agent_count 不是数据库列）
    skill.bound_agent_count = _bound_counts(db).get(skill.id, 0)  # type: ignore[attr-defined]
    return skill


@router.post("/import", response_model=SkillOut, status_code=201)
async def import_skill_package(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    username: str = Depends(require_auth),
) -> Skill:
    """上传 zip 技能包：解析清单生成技能，并保存原始包与附件文件。"""
    filename = file.filename or "skill.zip"
    if not filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="仅支持 .zip 格式的技能包")

    data = await file.read()
    try:
        parsed = parse_skill_package(data, filename)
    except SkillPackageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    _ensure_name_free(db, parsed.name)
    skill_id = uuid4().hex
    try:
        write_skill_package(skill_id, data, parsed.entries)
    except OSError as exc:
        raise HTTPException(status_code=500, detail="技能包文件保存失败") from exc

    skill = Skill(
        id=skill_id,
        name=parsed.name,
        description=parsed.description,
        instruction=parsed.instruction,
        enabled=True,
        source="zip",
        package_name=filename,
        files=parsed.files,
        author=username,
    )
    try:
        db.add(skill)
        db.commit()
        db.refresh(skill)
    except Exception:
        db.rollback()
        remove_skill_package(skill_id)
        raise
    return skill


@router.get("/{skill_id}/package")
def download_skill_package(skill_id: str, db: Session = Depends(get_db)) -> FileResponse:
    """下载技能包原始 zip（仅上传来源的技能存在）。"""
    skill = _get(db, skill_id)
    path = package_path(skill_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail="该技能没有可下载的技能包")
    return FileResponse(
        path,
        media_type="application/zip",
        filename=skill.package_name or f"{skill.name}.zip",
    )


@router.get("", response_model=list[SkillOut])
def list_skills(db: Session = Depends(get_db)) -> list[Skill]:
    skills = db.query(Skill).order_by(Skill.created_at).all()
    counts = _bound_counts(db)
    for skill in skills:
        skill.bound_agent_count = counts.get(skill.id, 0)  # type: ignore[attr-defined]
    return skills


@router.post("", response_model=SkillOut, status_code=201)
def create_skill(
    body: SkillIn,
    db: Session = Depends(get_db),
    username: str = Depends(require_auth),
) -> Skill:
    _ensure_name_free(db, body.name)
    skill = Skill(**body.model_dump(), author=username)
    db.add(skill)
    db.commit()
    db.refresh(skill)
    return _with_bounds(db, skill)


@router.put("/{skill_id}", response_model=SkillOut)
def update_skill(skill_id: str, body: SkillIn, db: Session = Depends(get_db)) -> Skill:
    skill = _get(db, skill_id)
    _ensure_name_free(db, body.name, exclude_id=skill_id)
    for field, value in body.model_dump().items():
        setattr(skill, field, value)
    db.commit()
    db.refresh(skill)
    return _with_bounds(db, skill)


@router.post("/{skill_id}/toggle", response_model=SkillOut)
def toggle_skill(skill_id: str, db: Session = Depends(get_db)) -> Skill:
    skill = _get(db, skill_id)
    skill.enabled = not skill.enabled
    db.commit()
    db.refresh(skill)
    return _with_bounds(db, skill)


@router.delete("/{skill_id}", status_code=204)
def delete_skill(skill_id: str, db: Session = Depends(get_db)) -> None:
    skill = _get(db, skill_id)
    # 解绑所有引用该技能的预设，保持绑定关系始终有效
    for preset in db.query(Preset).filter(Preset.skill_ids.is_not(None)).all():
        ids = list(preset.skill_ids or [])
        if skill_id in ids:
            preset.skill_ids = [item for item in ids if item != skill_id]
    db.delete(skill)
    db.commit()
    remove_skill_package(skill_id)
