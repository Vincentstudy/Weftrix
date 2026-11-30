"""认证 API：本地账号 / LDAP 登录签发令牌、查询当前用户与权限。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.audit import record_login
from ..core.ldap_auth import LdapError, authenticate, config_dict
from ..core.rbac import (
    ALL_PERMISSION_CODES,
    PERMISSION_CATALOG,
    SUPERUSER_PERMISSION,
    current_token_scopes,
    effective_codes,
    is_superuser,
    permissions_of,
    roles_of,
)
from ..core.security import issue_token, require_auth, verify_password
from ..core.sms_auth import (
    SmsError,
    is_login_enabled,
    issue_code,
    normalize_phone,
    verify_code,
)
from ..core import user_tokens
from ..database import get_db
from ..models import LdapConfig, OidcConfig, Role, User, UserRole, UserToken
from ..schemas import (
    PermissionGroupOut,
    UserTokenCreatedOut,
    UserTokenIn,
    UserTokenOut,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str
    use_ldap: bool = False


class LoginOut(BaseModel):
    token: str
    username: str
    display_name: str = ""
    auth_source: str = "local"
    roles: list[str] = []
    permissions: list[str] = []
    is_superuser: bool = False


class LoginMethodsOut(BaseModel):
    """登录页可用的外部认证入口。"""

    ldap_enabled: bool = False
    oidc_enabled: bool = False
    oidc_button_text: str = "一键单点登录"
    sms_enabled: bool = False


class SmsCodeIn(BaseModel):
    phone: str = Field(min_length=6, max_length=32)


class SmsCodeOut(BaseModel):
    expires_in: int
    resend_in: int
    # 未配置短信网关且允许调试时返回，供内网自测；生产环境为空
    debug_code: str = ""
    delivered: bool = False
    # 通道下发失败时的可读原因（前端提示用户联系管理员）
    error: str = ""


class SmsLoginIn(BaseModel):
    phone: str = Field(min_length=6, max_length=32)
    code: str = Field(min_length=4, max_length=8)


@router.get("/login-methods", response_model=LoginMethodsOut)
def login_methods(db: Session = Depends(get_db)) -> LoginMethodsOut:
    ldap_cfg = db.get(LdapConfig, "default")
    oidc_cfg = db.get(OidcConfig, "default")
    oidc_enabled = bool(oidc_cfg and oidc_cfg.enabled)
    return LoginMethodsOut(
        ldap_enabled=bool(ldap_cfg and ldap_cfg.enabled) and not oidc_enabled,
        oidc_enabled=oidc_enabled,
        oidc_button_text=(oidc_cfg.login_button_text if oidc_cfg else "") or "一键单点登录",
        sms_enabled=is_login_enabled(db),
    )


def _login_out(db: Session, user: User) -> LoginOut:
    codes = permissions_of(db, user)
    return LoginOut(
        token=issue_token(user.username),
        username=user.username,
        display_name=user.display_name or user.username,
        auth_source=user.auth_source or "local",
        roles=[role.name for role in roles_of(db, user)],
        permissions=sorted(codes),
        is_superuser=is_superuser(codes),
    )


def _ldap_login(db: Session, body: LoginIn) -> LoginOut:
    cfg = db.get(LdapConfig, "default")
    if cfg is None or not cfg.enabled:
        raise HTTPException(status_code=401, detail="LDAP 登录未启用，请联系管理员在设置中开启")

    try:
        info = authenticate(config_dict(cfg), body.username, body.password)
    except LdapError as exc:
        raise HTTPException(status_code=401, detail=f"LDAP 登录失败：{exc}") from exc

    user = db.query(User).filter(User.username == body.username).first()
    if user is None:
        if not cfg.auto_create_user:
            raise HTTPException(status_code=403, detail="该 LDAP 用户尚未开通平台账号，请联系管理员")
        user = User(
            username=body.username,
            password_hash="",
            salt="",
            auth_source="ldap",
            display_name=info.get("display_name") or body.username,
        )
        db.add(user)
        db.flush()
        if cfg.default_role_id:
            role = db.get(Role, cfg.default_role_id)
            if role is not None:
                db.add(UserRole(user_id=user.id, role_id=role.id))
        db.commit()
        db.refresh(user)
    else:
        if (user.auth_source or "local") != "ldap":
            raise HTTPException(status_code=409, detail="用户名与本地账号冲突，无法通过 LDAP 登录")
        # 同步目录中的显示名，便于界面展示
        display_name = info.get("display_name") or ""
        if display_name and display_name != user.display_name:
            user.display_name = display_name
            db.commit()
            db.refresh(user)

    return _login_out(db, user)


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)) -> LoginOut:
    if body.use_ldap:
        result = _ldap_login(db, body)
        record_login(request, result.username, "LDAP 登录")
        return result

    user = db.query(User).filter(User.username == body.username).first()
    if user is None or (user.auth_source or "local") != "local":
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    if not verify_password(body.password, user.salt, user.password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    result = _login_out(db, user)
    record_login(request, result.username, "账号密码登录")
    return result


@router.post("/sms/code", response_model=SmsCodeOut)
def send_sms_code(body: SmsCodeIn, db: Session = Depends(get_db)) -> SmsCodeOut:
    """向已绑定平台账号的手机号下发登录验证码。"""
    if not is_login_enabled(db):
        raise HTTPException(status_code=403, detail="手机验证码登录未开启")
    try:
        phone = normalize_phone(body.phone)
    except SmsError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    user = db.query(User).filter(User.phone == phone).first()
    if user is None:
        raise HTTPException(status_code=404, detail="该手机号未绑定平台账号，请联系管理员")
    if (user.auth_source or "local") != "local":
        raise HTTPException(status_code=403, detail="该账号不支持验证码登录，请使用统一认证登录")

    try:
        info = issue_code(phone)
    except SmsError as exc:
        raise HTTPException(status_code=429 if "频繁" in str(exc) else 502, detail=str(exc)) from exc
    return SmsCodeOut(**info)


@router.post("/sms/login", response_model=LoginOut)
def sms_login(body: SmsLoginIn, request: Request, db: Session = Depends(get_db)) -> LoginOut:
    """手机号 + 短信验证码登录。"""
    if not is_login_enabled(db):
        raise HTTPException(status_code=403, detail="手机验证码登录未开启")
    try:
        phone = normalize_phone(body.phone)
        verify_code(phone, body.code)
    except SmsError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    user = db.query(User).filter(User.phone == phone).first()
    if user is None or (user.auth_source or "local") != "local":
        raise HTTPException(status_code=401, detail="该手机号未绑定平台账号")
    result = _login_out(db, user)
    record_login(request, result.username, "手机验证码登录")
    return result


@router.get("/me")
def me(username: str = Depends(require_auth), db: Session = Depends(get_db)) -> dict:
    user = db.query(User).filter(User.username == username).first()
    if user is None:
        return {
            "username": username,
            "display_name": username,
            "auth_source": "local",
            "roles": [],
            "permissions": [],
            "is_superuser": False,
        }
    codes = effective_codes(permissions_of(db, user), current_token_scopes())
    return {
        "username": user.username,
        "display_name": user.display_name or user.username,
        "auth_source": user.auth_source or "local",
        "roles": [role.name for role in roles_of(db, user)],
        "permissions": sorted(codes),
        "is_superuser": is_superuser(codes),
    }


# ---------------------------------------------------------------- 个人中心
def _require_user(db: Session, username: str) -> User:
    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise HTTPException(status_code=404, detail="账号不存在")
    return user


def _normalize_token_permissions(db: Session, user: User, requested: list[str]) -> list[str]:
    """校验令牌权限范围。

    不勾选任何权限时返回空列表，表示令牌跟随账号当前权限（管理员授权即生效）；
    勾选时只能是目录内的模块级权限，且必须为本人已拥有的权限。
    """
    codes = [code.strip() for code in requested if code.strip()]
    normalized = sorted(dict.fromkeys(codes))
    if not normalized:
        return []
    owned = permissions_of(db, user)
    for code in normalized:
        if code == SUPERUSER_PERMISSION:
            raise HTTPException(status_code=400, detail="权限范围不能使用通配权限 *")
        if code not in ALL_PERMISSION_CODES:
            raise HTTPException(status_code=400, detail=f"未知权限码: {code}")
        if not is_superuser(owned) and code not in owned:
            raise HTTPException(status_code=400, detail=f"不能授予本人未拥有的权限: {code}")
    return normalized


@router.get("/permission-catalog", response_model=list[PermissionGroupOut])
def permission_catalog(username: str = Depends(require_auth)) -> list[dict]:
    """权限目录：个人中心展示与新建令牌时选择权限范围使用（登录即可访问）。"""
    return PERMISSION_CATALOG


@router.get("/tokens", response_model=list[UserTokenOut])
def list_tokens(
    username: str = Depends(require_auth), db: Session = Depends(get_db)
) -> list[UserToken]:
    user = _require_user(db, username)
    return (
        db.query(UserToken)
        .filter(UserToken.user_id == user.id)
        .order_by(UserToken.created_at.desc())
        .all()
    )


@router.post("/tokens", response_model=UserTokenCreatedOut, status_code=201)
def create_token(
    body: UserTokenIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> UserTokenCreatedOut:
    """新建个人访问令牌；明文令牌只在本次响应返回。"""
    user = _require_user(db, username)
    permissions = _normalize_token_permissions(db, user, body.permissions)
    row, raw = user_tokens.create_token(
        db,
        user=user,
        name=body.name.strip(),
        permissions=permissions,
        expires_in_days=body.expires_in_days,
    )
    return UserTokenCreatedOut(token=raw, item=UserTokenOut.model_validate(row))


@router.delete("/tokens/{token_id}", status_code=204)
def revoke_token(
    token_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> None:
    """撤销令牌：立即失效，记录保留以便追溯。"""
    user = _require_user(db, username)
    row = db.get(UserToken, token_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="令牌不存在")
    row.enabled = False
    db.commit()
