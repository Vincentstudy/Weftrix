"""LDAP 用户过滤器构造与用户定位测试。

覆盖两类场景：
1. 只配置对象类过滤器（未包含 {username}）时，应与 uid / sAMAccountName / cn 自动组合；
2. 同名账号分布在不同 OU（cn/uid 完全相同）时，用用户密码逐个绑定确认登录账号。
"""
from __future__ import annotations

import pytest

from app.core import ldap_auth
from app.core.ldap_auth import (
    LdapError,
    _login_filters,
    _resolve_user_candidates,
    _wrap_filter,
    authenticate,
)


class _Entry:
    def __init__(self, dn: str = "uid=jdoe,ou=users,dc=example,dc=com"):
        self.entry_dn = dn

    def __getitem__(self, key: str):
        raise KeyError(key)


class _Conn:
    """最小 ldap3 连接替身：按过滤器返回预设结果并记录检索顺序。"""

    def __init__(self, result_map: dict[str, list[_Entry]]):
        self.result_map = result_map
        self.calls: list[str] = []
        self.entries: list[_Entry] = []
        self.result = {"result": 0}
        self.bound_dn = ""

    def search(self, base: str, ldap_filter: str, **kwargs):
        self.calls.append(ldap_filter)
        self.entries = self.result_map.get(ldap_filter, [])
        return bool(self.entries)

    def unbind(self) -> None:
        pass


def test_filter_with_placeholder_used_first():
    filters = _login_filters("(uid={username})", "jdoe")
    assert filters[0] == "(uid=jdoe)"
    # 模板命中多个用户时仍可用更精确的属性兜底
    assert filters[1:] == ["(uid=jdoe)", "(sAMAccountName=jdoe)", "(cn=jdoe)"]
    assert _login_filters("(cn={username})", "a*b")[0] == "(cn=a\\2ab)"


def test_objectclass_filter_combines_with_login_attributes():
    assert _login_filters("(objectclass=inetorgperson)", "jdoe") == [
        "(&(objectclass=inetorgperson)(uid=jdoe))",
        "(&(objectclass=inetorgperson)(sAMAccountName=jdoe))",
        "(&(objectclass=inetorgperson)(cn=jdoe))",
    ]


def test_bare_filter_is_wrapped_and_empty_uses_login_attributes():
    assert _wrap_filter("objectclass=inetorgperson") == "(objectclass=inetorgperson)"
    assert _login_filters("objectclass=inetorgperson", "jdoe")[0] == (
        "(&(objectclass=inetorgperson)(uid=jdoe))"
    )
    assert _login_filters("", "jdoe") == [
        "(uid=jdoe)",
        "(sAMAccountName=jdoe)",
        "(cn=jdoe)",
    ]


def test_resolve_user_prefers_uid_match():
    """配置只写对象类时，按 uid 最先命中即可登录，不再因整类命中而报多用户。"""
    conn = _Conn({"(&(objectclass=inetorgperson)(uid=jdoe))": [_Entry()]})
    candidates = _resolve_user_candidates(
        conn,
        {"user_search_base": "dc=example,dc=com", "user_filter": "(objectclass=inetorgperson)"},
        "jdoe",
    )
    assert [dn for dn, _ in candidates] == [_Entry().entry_dn]
    assert candidates[0][1]["display_name"] == "jdoe"
    assert conn.calls == ["(&(objectclass=inetorgperson)(uid=jdoe))"]


def test_ambiguous_cn_config_falls_back_to_uid():
    """默认 (cn={username}) 命中多个同名条目时，自动用 uid 精确定位。"""
    cn_filter = "(cn=jdoe)"
    uid_filter = "(uid=jdoe)"
    conn = _Conn({cn_filter: [_Entry("a"), _Entry("b")], uid_filter: [_Entry()]})
    candidates = _resolve_user_candidates(
        conn, {"user_search_base": "dc=example,dc=com", "user_filter": "(cn={username})"}, "jdoe"
    )
    assert [dn for dn, _ in candidates] == [_Entry().entry_dn]
    assert conn.calls == [cn_filter, uid_filter]


def test_no_fallback_when_configured_filter_misses():
    """用户配置的过滤器无命中时直接判为不存在，不擅自按其它属性放行。"""
    missed = "(&(objectclass=person)(mail=jdoe))"
    conn = _Conn({missed: []})
    with pytest.raises(LdapError) as exc:
        _resolve_user_candidates(
            conn,
            {"user_search_base": "dc=example,dc=com", "user_filter": "(&(objectclass=person)(mail={username}))"},
            "jdoe",
        )
    assert "未找到用户" in str(exc.value)
    assert conn.calls == [missed]


def test_same_attribute_matches_many_returns_all_candidates():
    conn = _Conn(
        {
            "(&(objectclass=inetorgperson)(uid=jdoe))": [_Entry("a"), _Entry("b"), _Entry("c")],
            "(&(objectclass=inetorgperson)(cn=jdoe))": [_Entry("a"), _Entry("b"), _Entry("c")],
        }
    )
    candidates = _resolve_user_candidates(
        conn, {"user_search_base": "dc=example,dc=com", "user_filter": "(objectclass=inetorgperson)"}, "jdoe"
    )
    # 同名账号无法靠属性区分，全部返回交给密码绑定确认
    assert [dn for dn, _ in candidates] == ["a", "b", "c"]


def test_resolve_user_reports_not_found():
    conn = _Conn({})
    with pytest.raises(LdapError) as exc:
        _resolve_user_candidates(
            conn, {"user_search_base": "dc=example,dc=com", "user_filter": "(objectclass=inetorgperson)"}, "jdoe"
        )
    assert "未找到用户" in str(exc.value)


def test_authenticate_picks_candidate_whose_password_matches(monkeypatch):
    """同名账号分布在多个 OU 时，用密码绑定选出真正登录的那个 DN。"""
    entries = [_Entry("cn=jdoe,cn=Example Electronics,ou=Example Corp,dc=example,dc=com"), _Entry("cn=jdoe,cn=Example Software,ou=Example Corp,dc=example,dc=com")]
    service = _Conn({"(cn=jdoe)": entries, "(uid=jdoe)": entries})
    attempts: list[str] = []

    def fake_bind(config, user, password):
        attempts.append(user)
        if user == config.get("bind_dn"):
            return service
        if user == entries[1].entry_dn and password == "UserPass123!":
            return _Conn({})
        raise LdapError("用户名或密码错误")

    monkeypatch.setattr(ldap_auth, "_bind", fake_bind)
    result = authenticate(
        {
            "server_url": "ldap://127.0.0.1:389",
            "bind_dn": "cn=admin,dc=example,dc=com",
            "bind_password": "secret",
            "user_search_base": "ou=Example Corp,dc=example,dc=com",
            "user_filter": "(cn={username})",
        },
        "jdoe",
        "UserPass123!",
    )
    assert result["dn"] == entries[1].entry_dn
    assert attempts == ["cn=admin,dc=example,dc=com", entries[0].entry_dn, entries[1].entry_dn]


def test_authenticate_reports_wrong_password_for_duplicate_accounts(monkeypatch):
    entries = [_Entry("cn=jdoe,cn=Example Electronics,ou=Example Corp,dc=example,dc=com"), _Entry("cn=jdoe,cn=Example Software,ou=Example Corp,dc=example,dc=com")]
    service = _Conn({"(cn=jdoe)": entries, "(uid=jdoe)": entries})

    def fake_bind(config, user, password):
        if user == config.get("bind_dn"):
            return service
        raise LdapError("用户名或密码错误")

    monkeypatch.setattr(ldap_auth, "_bind", fake_bind)
    with pytest.raises(LdapError) as exc:
        authenticate(
            {
                "bind_dn": "cn=admin,dc=example,dc=com",
                "bind_password": "secret",
                "user_search_base": "ou=Example Corp,dc=example,dc=com",
                "user_filter": "(cn={username})",
            },
            "jdoe",
            "wrong",
        )
    assert "用户名或密码错误" in str(exc.value)
    assert "2 个同名账号" in str(exc.value)
