"""OIDC 单点登录路由：跳转授权 / 回调换取令牌。

仅当设置中启用 OIDC 时可用；回调成功后签发平台令牌并重定向前端
`/login?sso_token=...`，由登录页写入本地登录态。
"""
from __future__ import annotations

import logging
from urllib.parse import urlencode, urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..core.oidc_client import (
    OidcError,
    build_authorize_url,
    discover,
    exchange_code,
    fetch_claims,
    make_state,
    verify_state,
)
from ..core.security import issue_token
from ..database import get_db
from ..models import OidcConfig, User

router = APIRouter(prefix="/api/auth/oidc", tags=["oidc-auth"])
logger = logging.getLogger(__name__)


def _load_cfg(db: Session) -> OidcConfig:
    cfg = db.get(OidcConfig, "default")
    if cfg is None or not cfg.enabled:
        raise HTTPException(status_code=404, detail="OIDC 单点登录未启用")
    missing = [
        name
        for name, value in (
            ("Issuer URL", cfg.issuer_url),
            ("Client ID", cfg.client_id),
            ("回调地址", cfg.redirect_uri),
        )
        if not (value or "").strip()
    ]
    if missing:
        raise HTTPException(status_code=400, detail=f"OIDC 配置不完整：缺少 {'、'.join(missing)}")
    return cfg


def _frontend_base(cfg: OidcConfig | None, request: Request) -> str:
    parsed = urlparse((cfg.redirect_uri if cfg else "") or "")
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return str(request.base_url).rstrip("/")


def _fail(base: str, message: str) -> RedirectResponse:
    return RedirectResponse(f"{base}/login?{urlencode({'sso_error': message})}", status_code=302)


def _upsert_user(db: Session, cfg: OidcConfig, claims: dict) -> User:
    username = str(claims.get(cfg.username_claim) or "").strip()
    if not username:
        username = str(
            claims.get("preferred_username") or claims.get("email") or claims.get("sub") or ""
        ).strip()
    if not username:
        raise OidcError("OIDC 返回信息中缺少用户名")
    display_name = str(claims.get(cfg.display_name_claim) or "").strip() or str(
        claims.get("name") or ""
    ).strip()

    user = db.query(User).filter(User.username == username).first()
    if user is None:
        user = User(
            username=username,
            password_hash="",
            salt="",
            auth_source="oidc",
            display_name=display_name or username,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
    if (user.auth_source or "local") == "local":
        raise OidcError(f"用户名 {username} 与本地账号冲突，无法通过 OIDC 登录")
    changed = False
    if display_name and user.display_name != display_name:
        user.display_name = display_name
        changed = True
    if (user.auth_source or "") != "oidc":
        user.auth_source = "oidc"
        changed = True
    if changed:
        db.commit()
        db.refresh(user)
    return user


@router.get("/login")
async def oidc_login(db: Session = Depends(get_db)) -> RedirectResponse:
    cfg = _load_cfg(db)
    try:
        meta = await discover(cfg.issuer_url)
    except OidcError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return RedirectResponse(build_authorize_url(cfg, meta, make_state()), status_code=302)


@router.get("/callback")
async def oidc_callback(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
    error_description: str = "",
    db: Session = Depends(get_db),
) -> RedirectResponse:
    cfg = db.get(OidcConfig, "default")
    base = _frontend_base(cfg, request)

    if error:
        return _fail(base, error_description or f"身份提供方返回错误：{error}")
    if cfg is None or not cfg.enabled:
        return _fail(base, "OIDC 单点登录未启用")
    if not code:
        return _fail(base, "缺少授权码")
    if not verify_state(state):
        return _fail(base, "登录状态已失效，请重试")

    try:
        meta = await discover(cfg.issuer_url)
        tokens = await exchange_code(cfg, meta, code)
        claims = await fetch_claims(cfg, meta, tokens)
        user = _upsert_user(db, cfg, claims)
    except OidcError as exc:
        logger.warning("OIDC 登录失败：%s", exc)
        return _fail(base, str(exc))
    except Exception:  # noqa: BLE001
        logger.exception("OIDC 登录异常")
        return _fail(base, "单点登录失败，请联系管理员")

    return RedirectResponse(
        f"{base}/login?{urlencode({'sso_token': issue_token(user.username)})}", status_code=302
    )
