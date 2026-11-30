"""个人访问令牌：生成、摘要校验与权限范围解析。

设计约定：
- 令牌明文形如 ``wf_pat_<随机串>``，只在创建时返回一次，数据库仅存 SHA-256 摘要；
- 令牌默认跟随账号权限（管理员授权即生效）；可选地保存一份权限子集，
  实际生效权限 = 用户角色权限 ∩ 令牌范围（见 rbac.effective_codes）；
- 同一令牌可同时用于 REST API 与平台 MCP Server（``/platform/mcp``）。
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from ..models import User, UserToken

TOKEN_PREFIX = "wf_pat_"
# 列表展示用的前缀长度：wf_pat_ + 6 位随机串，足以区分不同令牌
_DISPLAY_PREFIX_LEN = len(TOKEN_PREFIX) + 6
# 高频调用时不每次都写 last_used_at，避免 API 鉴权产生额外写放大
_LAST_USED_THROTTLE = timedelta(seconds=60)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.strip().encode("utf-8")).hexdigest()


def is_api_token(raw: str) -> bool:
    """是否为个人访问令牌（登录会话令牌为 base64url.exp 签名格式）。"""
    return bool(raw) and raw.startswith(TOKEN_PREFIX)


def _generate() -> tuple[str, str, str]:
    """返回 (明文, 摘要, 展示前缀)。"""
    raw = f"{TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
    return raw, hash_token(raw), raw[:_DISPLAY_PREFIX_LEN]


def create_token(
    db: Session,
    *,
    user: User,
    name: str,
    permissions: list[str],
    expires_in_days: int,
) -> tuple[UserToken, str]:
    """创建令牌并返回 (记录, 明文)；明文禁止再次持久化。"""
    raw, digest, prefix = _generate()
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=expires_in_days)
        if expires_in_days > 0
        else None
    )
    row = UserToken(
        user_id=user.id,
        username=user.username,
        name=name,
        token_hash=digest,
        token_prefix=prefix,
        permissions=list(permissions),
        enabled=True,
        expires_at=expires_at,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, raw


def lookup_token(raw: str) -> tuple[str, set[str] | None] | None:
    """按摘要查找令牌，返回 (用户名, 权限范围)。

    权限范围为 None 表示令牌跟随账号当前权限（管理员授权即生效）。
    令牌不存在、已撤销或已过期时返回 None。仅当超过节流窗口才刷新 last_used_at。
    """
    from ..database import SessionLocal

    digest = hash_token(raw)
    with SessionLocal() as db:
        row = db.query(UserToken).filter(UserToken.token_hash == digest).first()
        if row is None or not row.enabled:
            return None
        now = datetime.now(timezone.utc)
        if row.expires_at is not None:
            expires = row.expires_at
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            if expires <= now:
                return None
        last = row.last_used_at
        if last is not None and last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        if last is None or now - last > _LAST_USED_THROTTLE:
            row.last_used_at = now
            db.commit()
        if row.permissions:
            return row.username, set(row.permissions)
        # 未设置权限范围：跟随账号当前权限，管理员调整授权后即时生效
        return row.username, None
