"""第三方知识库：服务商自动识别与候选地址推导。"""
from __future__ import annotations

import pytest

from app.core import knowledge_base as kb_core


def _ok_factory(rows: list[dict]):
    def adapter(cfg, base, key, timeout) -> list[dict]:
        return rows

    return adapter


def _fail_factory(message: str):
    def adapter(cfg, base, key, timeout) -> list[dict]:
        raise kb_core.KnowledgeBaseError(message)

    return adapter


def test_candidate_bases_normalizes_paths():
    assert kb_core._candidate_bases("ragflow", "http://host/api/v1/") == ["http://host"]
    assert kb_core._candidate_bases("dify", "http://host") == ["http://host/v1", "http://host"]
    assert kb_core._candidate_bases("dify", "http://host/v1") == ["http://host/v1"]
    assert kb_core._candidate_bases("weknora", "http://host") == [
        "http://host/api/v1",
        "http://host",
    ]


def test_probe_order_prefers_matching_suffix():
    assert kb_core._probe_order("http://host/api/v1")[0] == "weknora"
    assert kb_core._probe_order("http://host/v1")[0] == "dify"
    assert kb_core._probe_order("http://host")[0] == "ragflow"


def test_detect_falls_through_to_next_provider(monkeypatch):
    monkeypatch.setitem(
        kb_core._ADAPTERS, "ragflow", (_fail_factory("ragflow 401"), _fail_factory("x"))
    )
    monkeypatch.setitem(
        kb_core._ADAPTERS,
        "dify",
        (_ok_factory([{"id": "d1", "name": "运维知识库"}]), _fail_factory("x")),
    )
    provider, base, rows = kb_core._detect("http://host", "key", 5)
    assert provider == "dify"
    assert base == "http://host/v1"
    assert rows[0]["id"] == "d1"


def test_detect_raises_readable_error(monkeypatch):
    for name in ("ragflow", "dify", "weknora"):
        monkeypatch.setitem(
            kb_core._ADAPTERS, name, (_fail_factory(f"{name} 不可达"), _fail_factory("x"))
        )
    with pytest.raises(kb_core.KnowledgeBaseError) as exc:
        kb_core._detect("http://host", "key", 5)
    message = str(exc.value)
    assert "无法识别知识库服务商" in message
    assert "手动指定服务商" in message


def test_connection_rejects_unknown_provider():
    with pytest.raises(kb_core.KnowledgeBaseError):
        kb_core._connection(
            {"provider": "unknown", "base_url": "http://host", "api_key": "k"}
        )


def test_resolve_datasets_uses_detected_base(monkeypatch):
    monkeypatch.setitem(
        kb_core._ADAPTERS, "ragflow", (_fail_factory("401"), _fail_factory("x"))
    )
    monkeypatch.setitem(
        kb_core._ADAPTERS,
        "dify",
        (_ok_factory([{"id": "d2", "name": "工单库"}]), _fail_factory("x")),
    )
    provider, base, rows = kb_core.resolve_datasets(
        {"provider": "auto", "base_url": "http://host", "api_key": "k", "timeout_s": 5}
    )
    assert (provider, base) == ("dify", "http://host/v1")
    assert rows[0]["id"] == "d2"
