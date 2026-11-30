"""LDAP 接入配置 API：读取 / 保存 / 连接测试 / 拉取用户 / 同步到系统用户表。"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..core.ldap_auth import LdapError, config_dict, list_users, test_connection
from ..database import get_db
from ..models import LdapConfig, OidcConfig, Role, User
from ..schemas import LdapConfigIn, LdapConfigOut, LdapTestIn, LdapTestOut

router = APIRouter(prefix="/api/ldap", tags=["ldap"])


def _get_or_create(db: Session) -> LdapConfig:
    cfg = db.get(LdapConfig, "default")
    if cfg is None:
        cfg = LdapConfig(id="default")
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def _to_out(cfg: LdapConfig) -> LdapConfigOut:
    return LdapConfigOut(
        enabled=cfg.enabled,
        server_url=cfg.server_url,
        bind_dn=cfg.bind_dn,
        bind_password="",
        bind_password_set=bool(cfg.bind_password),
        base_dn=cfg.base_dn,
        user_search_base=cfg.user_search_base,
        user_filter=cfg.user_filter,
        user_dn_template=cfg.user_dn_template,
        use_starttls=cfg.use_starttls,
        connect_timeout=cfg.connect_timeout,
        default_role_id=cfg.default_role_id,
        auto_create_user=cfg.auto_create_user,
        updated_at=cfg.updated_at,
    )


def _apply(db: Session, cfg: LdapConfig, body: LdapConfigIn) -> None:
    if body.default_role_id and db.get(Role, body.default_role_id) is None:
        raise HTTPException(status_code=400, detail="默认角色不存在")
    if body.enabled:
        oidc_cfg = db.get(OidcConfig, "default")
        if oidc_cfg is not None and oidc_cfg.enabled:
            raise HTTPException(
                status_code=400,
                detail="OIDC 已启用，LDAP 与 OIDC 只能启用一个，请先在「OIDC」中停用",
            )
    data = body.model_dump(exclude={"bind_password", "default_role_id"})
    for field, value in data.items():
        setattr(cfg, field, value)
    cfg.default_role_id = body.default_role_id or None
    # 留空则沿用原密码，避免前端无法回显密码时误清空
    if body.bind_password:
        cfg.bind_password = body.bind_password
    cfg.updated_at = datetime.now(timezone.utc)


@router.get("/config", response_model=LdapConfigOut)
def get_config(db: Session = Depends(get_db)) -> LdapConfigOut:
    return _to_out(_get_or_create(db))


@router.put("/config", response_model=LdapConfigOut)
def save_config(body: LdapConfigIn, db: Session = Depends(get_db)) -> LdapConfigOut:
    cfg = _get_or_create(db)
    _apply(db, cfg, body)
    db.commit()
    db.refresh(cfg)
    return _to_out(cfg)


@router.post("/test", response_model=LdapTestOut)
def test_config(body: LdapTestIn, db: Session = Depends(get_db)) -> LdapTestOut:
    """测试连接：使用当前表单配置（未填密码则沿用已保存密码）。"""
    cfg = _get_or_create(db)
    data = config_dict(cfg)
    data.update(
        {
            "server_url": body.server_url,
            "bind_dn": body.bind_dn,
            "bind_password": body.bind_password or cfg.bind_password,
            "base_dn": body.base_dn,
            "user_search_base": body.user_search_base,
            "user_filter": body.user_filter,
            "user_dn_template": body.user_dn_template,
            "use_starttls": body.use_starttls,
            "connect_timeout": body.connect_timeout,
        }
    )
    result = test_connection(data, body.test_username, body.test_password)
    return LdapTestOut(**result)


@router.get("/users")
def fetch_users(
    search_base: str | None = Query(None, description="检索基准 DN，留空用已保存配置"),
    ldap_filter: str | None = Query(None, description="LDAP 过滤器，如 (cn=*) 或 (&(objectClass=user)(sn=张))"),
    limit: int = Query(200, ge=1, le=1000, description="最多返回数量"),
    db: Session = Depends(get_db),
) -> dict:
    """从 LDAP 目录拉取用户列表。

    需要先在「LDAP 接入」里配置好服务账号；连接失败时返回可读的中文错误。
    """
    cfg = _get_or_create(db)
    data = config_dict(cfg)
    if not data.get("server_url") or not data.get("bind_dn"):
        raise HTTPException(status_code=400, detail="请先保存 LDAP 服务器地址和 Bind DN")
    try:
        users = list_users(data, search_base=search_base, ldap_filter=ldap_filter, limit=limit)
    except LdapError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"total": len(users), "users": users}


@router.post("/sync")
def sync_users(
    search_base: str | None = Query(None),
    ldap_filter: str | None = Query(None),
    limit: int = Query(500, ge=1, le=2000),
    db: Session = Depends(get_db),
) -> dict:
    """把 LDAP 目录中的用户同步到系统 users 表（upsert 模式）。

    - 已存在用户：更新 mail / department / ldap_dn / display_name / last_synced_at
    - 新用户：创建记录，auth_source=ldap，沿用 LDAP display_name
    - 不覆盖 local 用户的密码 / auth_source
    """
    cfg = _get_or_create(db)
    data = config_dict(cfg)
    if not data.get("server_url") or not data.get("bind_dn"):
        raise HTTPException(status_code=400, detail="请先保存 LDAP 服务器地址和 Bind DN")
    try:
        ldap_users = list_users(data, search_base=search_base, ldap_filter=ldap_filter, limit=limit)
    except LdapError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    synced_at = datetime.now(timezone.utc)
    created = 0
    updated = 0
    skipped = 0

    for lu in ldap_users:
        username = lu["username"].strip().lower()
        if not username:
            skipped += 1
            continue
        existing = db.query(User).filter(User.username == username).first()
        if existing is None:
            # 新用户
            user = User(
                username=username,
                password_hash="",
                salt="",
                auth_source="ldap",
                display_name=lu.get("display_name") or username,
                mail=lu.get("mail") or "",
                department=lu.get("department") or "",
                ldap_dn=lu.get("dn") or "",
                last_synced_at=synced_at,
            )
            db.add(user)
            created += 1
        else:
            # 已存在：只更新 LDAP 同步字段，不碰密码和 auth_source
            if lu.get("display_name"):
                existing.display_name = lu["display_name"]
            existing.mail = lu.get("mail") or existing.mail
            existing.department = lu.get("department") or existing.department
            existing.ldap_dn = lu.get("dn") or existing.ldap_dn
            existing.last_synced_at = synced_at
            updated += 1

    db.commit()
    return {
        "ldap_total": len(ldap_users),
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "synced_at": synced_at.isoformat(),
    }
