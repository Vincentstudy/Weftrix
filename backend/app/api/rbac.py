"""RBAC 权限管控 API：权限清单、角色 CRUD、用户创建与角色分配。"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..core.rbac import (
    ALL_PERMISSION_CODES,
    PERMISSION_CATALOG,
    RESOURCE_SCOPES,
    SUPERUSER_PERMISSION,
    parse_permission,
    roles_of,
)
from ..core.security import hash_password
from ..core.sms_auth import SmsError, normalize_phone
from ..database import get_db
from ..models import KnowledgeBase, Preset, Role, User, UserRole
from ..schemas import (
    PermissionGroupOut,
    RbacUserIn,
    RbacUserOut,
    RoleBrief,
    RoleIn,
    RoleOut,
    UserPasswordIn,
    UserPhoneIn,
    UserRolesIn,
)

router = APIRouter(prefix="/api/rbac", tags=["rbac"])


def _validate_permissions(db: Session, codes: list[str]) -> list[str]:
    """校验权限码：模块级码必须在目录中，资源级码的资源必须真实存在。"""
    normalized = sorted({c.strip() for c in codes if c.strip()})
    if SUPERUSER_PERMISSION in normalized:
        raise HTTPException(status_code=400, detail="通配权限 * 仅限内置超级管理员角色")
    for code in normalized:
        if code.endswith(":"):
            raise HTTPException(status_code=400, detail=f"资源级权限缺少资源 id: {code}")
        base, resource_id = parse_permission(code)
        if base not in ALL_PERMISSION_CODES:
            raise HTTPException(status_code=400, detail=f"未知权限码: {code}")
        if not resource_id:
            continue
        kind = RESOURCE_SCOPES.get(base)
        if kind is None:
            raise HTTPException(status_code=400, detail=f"权限码不支持资源级授权: {code}")
        exists = (
            db.get(Preset, resource_id)
            if kind == "preset"
            else db.get(KnowledgeBase, resource_id)
        )
        if exists is None:
            raise HTTPException(status_code=400, detail=f"资源不存在或已被删除: {code}")
    return normalized


def _get_role(db: Session, role_id: str) -> Role:
    role = db.get(Role, role_id)
    if role is None:
        raise HTTPException(status_code=404, detail="角色不存在")
    return role


def _validate_role_ids(db: Session, role_ids: list[str]) -> list[str]:
    ids = list(dict.fromkeys(role_ids))
    for role_id in ids:
        if db.get(Role, role_id) is None:
            raise HTTPException(status_code=400, detail=f"角色不存在: {role_id}")
    return ids


def _normalize_optional_phone(raw: str) -> str:
    """空字符串表示不绑定；否则校验手机号格式。"""
    value = (raw or "").strip()
    if not value:
        return ""
    try:
        return normalize_phone(value)
    except SmsError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _user_out(db: Session, user: User) -> RbacUserOut:
    return RbacUserOut(
        id=user.id,
        username=user.username,
        display_name=user.display_name or "",
        auth_source=user.auth_source or "local",
        phone=user.phone or "",
        roles=[RoleBrief(id=r.id, name=r.name) for r in roles_of(db, user)],
        created_at=user.created_at,
    )


@router.get("/permissions", response_model=list[PermissionGroupOut])
def list_permissions() -> list[dict]:
    return PERMISSION_CATALOG


@router.get("/resources")
def list_resource_options(db: Session = Depends(get_db)) -> dict:
    """资源级授权可选项：Agent 预设与自有知识库，以及支持细化的权限码。"""
    presets = db.query(Preset).order_by(Preset.created_at).all()
    kbs = db.query(KnowledgeBase).order_by(KnowledgeBase.created_at.desc()).all()
    return {
        "resource_codes": RESOURCE_SCOPES,
        "presets": [{"id": row.id, "name": row.name} for row in presets],
        "knowledge_bases": [{"id": row.id, "name": row.name or row.id} for row in kbs],
    }


@router.get("/roles", response_model=list[RoleOut])
def list_roles(db: Session = Depends(get_db)) -> list[Role]:
    return db.query(Role).order_by(Role.is_builtin.desc(), Role.created_at).all()


@router.post("/roles", response_model=RoleOut, status_code=201)
def create_role(body: RoleIn, db: Session = Depends(get_db)) -> Role:
    if db.query(Role).filter(Role.name == body.name).first():
        raise HTTPException(status_code=409, detail=f"角色名已存在: {body.name}")
    role = Role(
        name=body.name,
        description=body.description,
        permissions=_validate_permissions(db, body.permissions),
        is_builtin=False,
    )
    db.add(role)
    db.commit()
    db.refresh(role)
    return role


@router.put("/roles/{role_id}", response_model=RoleOut)
def update_role(role_id: str, body: RoleIn, db: Session = Depends(get_db)) -> Role:
    role = _get_role(db, role_id)
    if SUPERUSER_PERMISSION in (role.permissions or []):
        raise HTTPException(status_code=400, detail="超级管理员角色不可修改")
    if role.is_builtin and body.name != role.name:
        raise HTTPException(status_code=400, detail="内置角色名称不可修改")
    if db.query(Role).filter(Role.name == body.name, Role.id != role_id).first():
        raise HTTPException(status_code=409, detail=f"角色名已存在: {body.name}")
    role.name = body.name
    role.description = body.description
    role.permissions = _validate_permissions(db, body.permissions)
    db.commit()
    db.refresh(role)
    return role


@router.delete("/roles/{role_id}", status_code=204)
def delete_role(role_id: str, db: Session = Depends(get_db)) -> None:
    role = _get_role(db, role_id)
    if role.is_builtin:
        raise HTTPException(status_code=400, detail="内置角色不可删除")
    if db.query(UserRole).filter(UserRole.role_id == role_id).count() > 0:
        raise HTTPException(status_code=409, detail="该角色仍被用户使用，请先解除分配")
    db.delete(role)
    db.commit()


@router.get("/users", response_model=list[RbacUserOut])
def list_users(db: Session = Depends(get_db)) -> list[RbacUserOut]:
    users = db.query(User).order_by(User.username).all()
    return [_user_out(db, user) for user in users]


@router.post("/users", response_model=RbacUserOut, status_code=201)
def create_user(body: RbacUserIn, db: Session = Depends(get_db)) -> RbacUserOut:
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status_code=409, detail=f"用户名已存在: {body.username}")
    phone = _normalize_optional_phone(body.phone)
    if phone and db.query(User).filter(User.phone == phone).first():
        raise HTTPException(status_code=409, detail="该手机号已绑定其他账号")
    role_ids = _validate_role_ids(db, body.role_ids)
    salt = uuid.uuid4().hex[:16]
    user = User(
        username=body.username,
        salt=salt,
        password_hash=hash_password(body.password, salt),
        auth_source="local",
        display_name=body.display_name or body.username,
        phone=phone or None,
    )
    db.add(user)
    db.flush()
    for role_id in role_ids:
        db.add(UserRole(user_id=user.id, role_id=role_id))
    db.commit()
    db.refresh(user)
    return _user_out(db, user)


@router.put("/users/{user_id}/phone", response_model=RbacUserOut)
def set_user_phone(
    user_id: str, body: UserPhoneIn, db: Session = Depends(get_db)
) -> RbacUserOut:
    """绑定 / 解绑用户手机号，用于手机验证码登录。"""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    if (user.auth_source or "local") != "local":
        raise HTTPException(status_code=403, detail="外部认证账号无需绑定手机号")
    phone = _normalize_optional_phone(body.phone)
    if phone:
        exists = db.query(User).filter(User.phone == phone, User.id != user.id).first()
        if exists:
            raise HTTPException(status_code=409, detail="该手机号已绑定其他账号")
    user.phone = phone or None
    db.commit()
    db.refresh(user)
    return _user_out(db, user)


@router.put("/users/{user_id}/password", response_model=RbacUserOut)
def set_user_password(
    user_id: str, body: UserPasswordIn, db: Session = Depends(get_db)
) -> RbacUserOut:
    """重置本地用户的登录密码；外部认证账号需到对应身份源修改。"""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    if (user.auth_source or "local") != "local":
        raise HTTPException(status_code=403, detail="外部认证账号请到对应身份源修改密码")
    salt = uuid.uuid4().hex[:16]
    user.salt = salt
    user.password_hash = hash_password(body.password, salt)
    db.commit()
    db.refresh(user)
    return _user_out(db, user)


@router.put("/users/{user_id}/roles", response_model=RbacUserOut)
def set_user_roles(user_id: str, body: UserRolesIn, db: Session = Depends(get_db)) -> RbacUserOut:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    role_ids = _validate_role_ids(db, body.role_ids)
    db.query(UserRole).filter(UserRole.user_id == user.id).delete()
    for role_id in role_ids:
        db.add(UserRole(user_id=user.id, role_id=role_id))
    db.commit()
    db.refresh(user)
    return _user_out(db, user)
