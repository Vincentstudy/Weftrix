"""OIDC / Keycloak 接入配置 API：读取 / 保存。

配置为单例行（id=default）；client_secret 仅落库不回传明文，
保存时留空表示沿用既有 secret。各端点由 Issuer 自动发现，无需单独维护。
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import LdapConfig, OidcConfig
from ..schemas import OidcConfigIn, OidcConfigOut

router = APIRouter(prefix="/api/oidc", tags=["oidc"])


def _get_or_create(db: Session) -> OidcConfig:
    cfg = db.get(OidcConfig, "default")
    if cfg is None:
        cfg = OidcConfig(id="default")
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def _to_out(cfg: OidcConfig) -> OidcConfigOut:
    return OidcConfigOut(
        enabled=cfg.enabled,
        issuer_url=cfg.issuer_url,
        logout_url=cfg.logout_url,
        client_id=cfg.client_id,
        client_secret="",
        client_secret_set=bool(cfg.client_secret),
        redirect_uri=cfg.redirect_uri,
        scope=cfg.scope,
        username_claim=cfg.username_claim,
        display_name_claim=cfg.display_name_claim,
        login_button_text=cfg.login_button_text,
        updated_at=cfg.updated_at,
    )


def _apply(cfg: OidcConfig, body: OidcConfigIn, db: Session) -> None:
    if body.enabled and not body.issuer_url.strip():
        raise HTTPException(status_code=400, detail="启用 OIDC 时需要填写 Issuer URL")
    if body.enabled and not body.client_id.strip():
        raise HTTPException(status_code=400, detail="启用 OIDC 时需要填写 Client ID")
    if body.enabled:
        ldap_cfg = db.get(LdapConfig, "default")
        if ldap_cfg is not None and ldap_cfg.enabled:
            raise HTTPException(
                status_code=400,
                detail="LDAP 已启用，OIDC 与 LDAP 只能启用一个，请先在「LDAP」中停用",
            )
    data = body.model_dump(exclude={"client_secret"})
    for field, value in data.items():
        setattr(cfg, field, value)
    if body.client_secret:
        cfg.client_secret = body.client_secret
    cfg.updated_at = datetime.now(timezone.utc)


@router.get("/config", response_model=OidcConfigOut)
def get_config(db: Session = Depends(get_db)) -> OidcConfigOut:
    return _to_out(_get_or_create(db))


@router.put("/config", response_model=OidcConfigOut)
def save_config(body: OidcConfigIn, db: Session = Depends(get_db)) -> OidcConfigOut:
    cfg = _get_or_create(db)
    _apply(cfg, body, db)
    db.commit()
    db.refresh(cfg)
    return _to_out(cfg)
