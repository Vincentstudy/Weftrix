"""LDAP 认证核心：服务账号绑定、用户 DN 定位、用户密码校验。

设计原则：
- 连接失败 / 目录不可达时快速失败并返回中文可读错误，绝不影响本地账号登录；
- 配置支持「直接 DN 模板」与「检索过滤器」两种定位方式；
- 不在此处落库，只做目录侧认证。
"""
from __future__ import annotations

import socket
from urllib.parse import urlparse

from ldap3 import BASE, NONE, SUBTREE, Connection, Server
from ldap3.core.exceptions import LDAPException
from ldap3.utils.conv import escape_filter_chars


class LdapError(Exception):
    """LDAP 操作失败，消息可直接展示给终端用户。"""


def _parse_server_url(url: str) -> tuple[str, int, bool]:
    raw = (url or "").strip()
    if "://" not in raw:
        raw = f"ldap://{raw}"
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "ldap").lower()
    if scheme not in ("ldap", "ldaps"):
        raise LdapError(f"不支持的 LDAP 协议 {scheme}，请使用 ldap:// 或 ldaps://")
    host = parsed.hostname
    if not host:
        raise LdapError("LDAP 地址无效，请填写如 ldap://ldap.example.com:389")
    port = parsed.port or (636 if scheme == "ldaps" else 389)
    return host, port, scheme == "ldaps"


def _friendly(exc: Exception) -> str:
    text = str(exc)
    lower = text.lower()
    if "invalidcredentials" in lower or "invalid credential" in lower:
        return "用户名或密码错误"
    if "socket" in lower or "connection" in lower or "timed out" in lower:
        return f"无法连接 LDAP 服务器（{text}）"
    if "size limit" in lower:
        return "检索结果过多，请缩小检索范围"
    return text or "LDAP 操作失败"


def _server(config: dict) -> Server:
    host, port, use_ssl = _parse_server_url(config.get("server_url", ""))
    timeout = int(config.get("connect_timeout") or 5)
    return Server(host, port=port, use_ssl=use_ssl, get_info=NONE, connect_timeout=timeout)


def _bind(config: dict, user: str | None, password: str | None) -> Connection:
    """建立连接并绑定，失败统一抛 LdapError。"""
    timeout = int(config.get("connect_timeout") or 5)
    conn = Connection(
        _server(config),
        user=user or None,
        password=password or None,
        receive_timeout=timeout,
        raise_exceptions=True,
        auto_bind=False,
    )
    try:
        if config.get("use_starttls") and not getattr(conn.server, "ssl", False):
            conn.open()
            conn.start_tls()
        conn.bind()
    except LDAPException as exc:
        try:
            conn.unbind()
        except Exception:
            pass
        raise LdapError(_friendly(exc)) from exc
    except (OSError, socket.error) as exc:
        raise LdapError(f"无法连接 LDAP 服务器（{exc}）") from exc
    return conn


def _attr(entry, name: str) -> str:
    try:
        value = entry[name].value
        return str(value) if value else ""
    except Exception:
        return ""


# 登录名可能落在不同属性：OpenLDAP 用 uid，AD 用 sAMAccountName，部分目录用 cn
_LOGIN_ATTRIBUTES = ("uid", "sAMAccountName", "cn")
_SEARCH_ATTRIBUTES = [
    "cn",
    "uid",
    "sAMAccountName",
    "displayName",
    "sn",
    "givenName",
    "mail",
    "department",
    "description",
]


def _wrap_filter(flt: str) -> str:
    """保证过滤器带括号，避免用户只填 ``objectclass=inetorgperson``。"""
    value = (flt or "").strip()
    if not value:
        return ""
    return value if value.startswith("(") else f"({value})"


def _login_filters(user_filter: str, username: str) -> list[str]:
    """构造按用户名定位用户的候选过滤器（按优先级排序）。

    - 过滤器含 ``{username}``：先按模板检索；若命中多个用户，再依次用
      uid / sAMAccountName / cn 收紧定位；
    - 过滤器不含占位符（如只写了 ``(objectclass=inetorgperson)``）：
      直接与 uid / sAMAccountName / cn 组合，避免整类对象被全部命中；
    - 未配置过滤器：直接按 uid / sAMAccountName / cn 依次检索。
    """
    escaped = escape_filter_chars(username)
    template = _wrap_filter(user_filter)
    if template and "{username}" in template:
        primary = template.replace("{username}", escaped)
        return [primary, *(f"({attr}={escaped})" for attr in _LOGIN_ATTRIBUTES)]
    if template:
        return [f"(&{template}({attr}={escaped}))" for attr in _LOGIN_ATTRIBUTES]
    return [f"({attr}={escaped})" for attr in _LOGIN_ATTRIBUTES]


def _display_name(entry, username: str) -> str:
    """取目录中的真实姓名。

    AD 一般在 displayName 里放全名；OpenLDAP 常见做法是 cn 放账号、sn 放姓名，
    或者 cn 直接放中文姓名。因此顺序为：displayName → 真实姓名形态的 cn → sn
    → givenName → 用户名。
    """
    display = _attr(entry, "displayName")
    if display:
        return display
    cn = _attr(entry, "cn")
    if cn and cn.strip().lower() != username.strip().lower():
        return cn
    return _attr(entry, "sn") or _attr(entry, "givenName") or cn or username


def _department(entry) -> str:
    """部门：优先 department，其次 description（OpenLDAP 常用 description 存部门）。"""
    return _attr(entry, "department") or _attr(entry, "description")


def _config_dict(config) -> dict:
    """兼容 ORM 对象与普通 dict。"""
    if isinstance(config, dict):
        return config
    return {
        "server_url": config.server_url,
        "bind_dn": config.bind_dn,
        "bind_password": config.bind_password,
        "base_dn": config.base_dn,
        "user_search_base": config.user_search_base,
        "user_filter": config.user_filter,
        "user_dn_template": config.user_dn_template,
        "use_starttls": config.use_starttls,
        "connect_timeout": config.connect_timeout,
    }


def config_dict(config) -> dict:
    """公开的配置转换入口（供 API / 登录流程复用）。"""
    return _config_dict(config)


# 同名账号可能分布在多个 OU，逐个用用户密码绑定确认，限制尝试次数避免拖慢登录
_MAX_BIND_CANDIDATES = 10


def _entry_info(entry, username: str) -> dict:
    return {"display_name": _display_name(entry, username), "mail": _attr(entry, "mail")}


def _resolve_user_candidates(conn: Connection, config: dict, username: str) -> list[tuple[str, dict]]:
    """定位用户的候选列表 [(dn, 展示信息), ...]。

    - 配置了 DN 模板：直接返回该 DN；
    - 按过滤器检索：优先用户配置的过滤器（含 ``{username}`` 时按模板替换）；
      命中多个用户时继续用 uid / sAMAccountName / cn 收紧；仍无法唯一时返回全部
      候选，由调用方用「用户密码绑定」逐个确认——同一账号可能同时存在于多个 OU
      （cn/uid 完全相同），任何单一属性都无法区分。
    """
    template = (config.get("user_dn_template") or "").strip()
    if template:
        try:
            dn = template.format(
                username=username,
                base_dn=config.get("base_dn", ""),
                user_search_base=config.get("user_search_base", ""),
            )
        except (KeyError, IndexError) as exc:
            raise LdapError(f"用户 DN 模板占位符无效：{exc}") from exc
        return [(dn, {"display_name": username, "mail": ""})]

    base = (config.get("user_search_base") or config.get("base_dn") or "").strip()
    if not base:
        raise LdapError("未配置用户检索基准 DN，无法按用户名定位用户")

    filters = _login_filters(config.get("user_filter") or "", username)
    ambiguous: list[tuple[str, dict]] = []
    seen: set[str] = set()

    def _remember(entries) -> None:
        for entry in entries:
            if entry.entry_dn in seen:
                continue
            seen.add(entry.entry_dn)
            ambiguous.append((entry.entry_dn, _entry_info(entry, username)))

    for index, ldap_filter in enumerate(filters):
        try:
            ok = conn.search(
                base,
                ldap_filter,
                search_scope=SUBTREE,
                attributes=_SEARCH_ATTRIBUTES,
                size_limit=0,
            )
        except LDAPException as exc:
            raise LdapError(f"用户检索失败：{_friendly(exc)}") from exc

        # ldap3 在结果为空时 search 返回 False，但 result.code=0 仍代表检索成功
        result_code = (conn.result or {}).get("result")
        if not ok and result_code not in (0, None):
            detail = (conn.result or {}).get("message") or (conn.result or {}).get("description")
            raise LdapError(f"用户检索失败：{detail or '目录返回异常'}")

        entries = list(conn.entries)
        if len(entries) == 1:
            entry = entries[0]
            return [(entry.entry_dn, _entry_info(entry, username))]
        if len(entries) > 1:
            # 命中多个用户：记录候选，继续尝试更精确的属性
            _remember(entries)
            continue
        if index == 0:
            # 首个（用户配置的）过滤器就无命中，直接判定用户不存在
            raise LdapError(f"LDAP 中未找到用户：{username}")

    if ambiguous:
        return ambiguous
    raise LdapError(f"LDAP 中未找到用户：{username}")


def authenticate(config: dict, username: str, password: str) -> dict:
    """校验 LDAP 用户密码，成功返回 dn / display_name / mail。

    同名账号（同 uid/cn 分布在不同 OU）会逐个用用户密码绑定，密码匹配的那个即为登录用户。
    """
    data = _config_dict(config)
    if not username or not password:
        raise LdapError("请输入用户名和密码")

    conn = _bind(data, data.get("bind_dn"), data.get("bind_password"))
    try:
        candidates = _resolve_user_candidates(conn, data, username)
    except LdapError as exc:
        raise LdapError(f"LDAP 服务账号绑定成功，但{exc}") from exc
    finally:
        conn.unbind()

    last_error: LdapError | None = None
    for dn, info in candidates[:_MAX_BIND_CANDIDATES]:
        try:
            user_conn = _bind(data, dn, password)
        except LdapError as exc:
            last_error = exc
            continue
        user_conn.unbind()
        return {"dn": dn, **info}

    if last_error is not None and "用户名或密码错误" not in str(last_error):
        raise last_error
    if len(candidates) > 1:
        raise LdapError(
            f"用户名或密码错误（目录中存在 {len(candidates)} 个同名账号，密码均不匹配）"
        )
    raise last_error or LdapError("用户名或密码错误")


def list_users(
    config: dict,
    search_base: str | None = None,
    ldap_filter: str | None = None,
    limit: int = 200,
) -> list[dict]:
    """从目录检索用户列表（用于"拉取用户"预览）。

    默认过滤器：`(|(objectClass=user)(objectClass=inetOrgPerson))`（兼容 AD 与 OpenLDAP）。
    只拉取常用展示字段，不返回密码。
    """
    data = _config_dict(config)
    base = (search_base or data.get("user_search_base") or data.get("base_dn") or "").strip()
    if not base:
        raise LdapError("未配置检索基准 DN，无法拉取用户")

    default_filter = "(|(objectClass=user)(objectClass=inetOrgPerson))"
    final_filter = (ldap_filter or default_filter).strip()
    if not final_filter.startswith("("):
        final_filter = f"({final_filter})"

    conn = _bind(data, data.get("bind_dn"), data.get("bind_password"))
    try:
        attrs = [
            "cn",
            "uid",
            "sAMAccountName",
            "displayName",
            "sn",
            "givenName",
            "mail",
            "department",
            "description",
            "userPrincipalName",
            "objectClass",
        ]
        try:
            ok = conn.search(
                base,
                final_filter,
                search_scope=SUBTREE,
                attributes=attrs,
                size_limit=limit,
            )
        except LDAPException as exc:
            raise LdapError(f"用户列表检索失败：{_friendly(exc)}") from exc

        result_code = (conn.result or {}).get("result")
        if not ok and result_code not in (0, None):
            detail = (conn.result or {}).get("message") or (conn.result or {}).get("description")
            raise LdapError(f"用户列表检索失败：{detail or '目录返回异常'}")

        users: list[dict] = []
        for entry in conn.entries:
            # 取 username：优先 sAMAccountName（AD），其次 uid（OpenLDAP），最后 cn
            username = (
                _attr(entry, "sAMAccountName")
                or _attr(entry, "uid")
                or _attr(entry, "cn")
                or ""
            )
            # 跳过计算机账号、禁用账号等（cn 以 $ 结尾的是 AD 机器账号）
            if not username or username.endswith("$"):
                continue
            # 跳过没有 objectClass=user/inetOrgPerson 的（过滤器兜底）
            object_classes = [str(v) for v in (entry["objectClass"].values if "objectClass" in entry else [])]
            if "computer" in [oc.lower() for oc in object_classes]:
                continue

            users.append(
                {
                    "username": username,
                    "display_name": _display_name(entry, username),
                    "mail": _attr(entry, "mail") or _attr(entry, "userPrincipalName"),
                    "department": _department(entry),
                    "description": _attr(entry, "description"),
                    "dn": entry.entry_dn,
                }
            )
        return users
    finally:
        try:
            conn.unbind()
        except Exception:
            pass


def test_connection(config: dict, username: str = "", password: str = "") -> dict:
    """测试服务账号绑定 + 基准 DN 可读性，可选验证用户登录。"""
    data = _config_dict(config)
    result: dict = {
        "ok": False,
        "server_ok": False,
        "user_ok": None,
        "message": "",
        "user_dn": "",
        "display_name": "",
        "mail": "",
    }
    try:
        conn = _bind(data, data.get("bind_dn"), data.get("bind_password"))
    except LdapError as exc:
        result["message"] = f"服务账号绑定失败：{exc}"
        return result

    try:
        base = (data.get("user_search_base") or data.get("base_dn") or "").strip()
        if base:
            try:
                if not conn.search(base, "(objectClass=*)", search_scope=BASE, attributes=[]):
                    result["message"] = f"基准 DN 不可读：{conn.result.get('message') or base}"
                    return result
            except LDAPException as exc:
                result["message"] = f"基准 DN 不可读：{_friendly(exc)}"
                return result
        result["server_ok"] = True
    finally:
        conn.unbind()

    if username and password:
        try:
            info = authenticate(data, username, password)
        except LdapError as exc:
            result["user_ok"] = False
            result["message"] = f"服务账号绑定成功，用户认证失败：{exc}"
            return result
        result["user_ok"] = True
        result["user_dn"] = info.get("dn", "")
        result["display_name"] = info.get("display_name", "")
        result["mail"] = info.get("mail", "")
        result["message"] = "服务账号绑定成功，用户认证成功"
    else:
        result["message"] = "服务账号绑定成功，基准 DN 可读"

    result["ok"] = True
    return result
