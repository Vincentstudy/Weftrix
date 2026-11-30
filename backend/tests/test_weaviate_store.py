"""Weaviate REST 客户端单元测试：用 MockTransport 校验请求与响应解析。"""
from __future__ import annotations

import json
import uuid

import httpx
import pytest

from app.core import weaviate_store


@pytest.fixture
def mock_weaviate(monkeypatch):
    """把客户端换成 MockTransport，并记录全部请求。"""
    calls: list[dict] = []
    responses: list[httpx.Response] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode() if request.content else ""
        calls.append(
            {
                "method": request.method,
                "path": request.url.path,
                "body": json.loads(body) if body else None,
            }
        )
        if responses:
            return responses.pop(0)
        return httpx.Response(200, json={})

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(weaviate_store, "enabled", lambda: True)
    monkeypatch.setattr(weaviate_store, "base_url", lambda: "http://weaviate.test")
    monkeypatch.setattr(
        weaviate_store,
        "_client",
        lambda timeout=None: httpx.Client(
            transport=transport, base_url="http://weaviate.test", timeout=5
        ),
    )
    return calls, responses


def test_class_name_and_object_id_are_stable():
    kb_id = "8f14e45fceea167a5a36dedd4bea2543"
    assert weaviate_store.class_name(kb_id) == "Kb8f14e45fceea167a5a36dedd4bea2543"
    assert weaviate_store.class_name("kb-1") == "Kbkb1"
    # 32 位 id 转标准 UUID，且同一输入结果稳定
    first = weaviate_store.object_id(kb_id)
    assert str(uuid.UUID(first)) == first
    assert weaviate_store.object_id(kb_id) == first


def test_status_reports_connected(mock_weaviate):
    calls, responses = mock_weaviate
    responses.append(httpx.Response(200, json={"version": "1.39.2"}))
    data = weaviate_store.status()
    assert data["ok"] is True
    assert "1.39.2" in data["message"]
    assert calls[0]["path"] == "/v1/meta"


def test_status_disabled(monkeypatch):
    monkeypatch.setattr(weaviate_store, "enabled", lambda: False)
    data = weaviate_store.status()
    assert data["enabled"] is False
    assert data["ok"] is False
    assert "关键词" in data["message"]


def test_upsert_creates_class_when_missing(mock_weaviate):
    calls, responses = mock_weaviate
    responses.append(httpx.Response(200, json={"classes": []}))  # GET /v1/schema
    responses.append(httpx.Response(200, json={}))  # POST /v1/schema
    responses.append(httpx.Response(200, json=[{"result": {"status": "SUCCESS"}}]))  # batch

    count = weaviate_store.upsert_objects(
        "KbTest",
        [{"id": weaviate_store.object_id("c1"), "vector": [0.1, 0.2], "properties": {"kb_id": "kb"}}],
    )
    assert count == 1
    assert [call["method"] for call in calls] == ["GET", "POST", "POST"]
    schema = calls[1]["body"]
    assert schema["class"] == "KbTest"
    assert schema["vectorizer"] == "none"
    batch = calls[2]["body"]
    assert batch["objects"][0]["class"] == "KbTest"
    assert batch["objects"][0]["vector"] == [0.1, 0.2]


def test_upsert_reports_partial_failure(mock_weaviate):
    calls, responses = mock_weaviate
    responses.append(httpx.Response(200, json={"classes": [{"class": "KbTest"}]}))
    responses.append(
        httpx.Response(200, json=[{"result": {"status": "FAILED", "errors": {"error": ["x"]}}}])
    )
    with pytest.raises(weaviate_store.VectorStoreError):
        weaviate_store.upsert_objects(
            "KbTest", [{"id": weaviate_store.object_id("c1"), "vector": [0.1], "properties": {}}]
        )


def test_near_vector_maps_distance_to_similarity(mock_weaviate):
    calls, responses = mock_weaviate
    responses.append(
        httpx.Response(
            200,
            json={
                "data": {
                    "Get": {
                        "KbTest": [
                            {
                                "kb_id": "kb1",
                                "kb_type": "document",
                                "doc_id": "doc1",
                                "chunk_id": "c1",
                                "title": "手册",
                                "filename": "manual.txt",
                                "question": "",
                                "content": "连接池超时排查",
                                "ordinal": 2,
                                "_additional": {"id": "x", "distance": 0.25},
                            }
                        ]
                    }
                }
            },
        )
    )
    rows = weaviate_store.near_vector("KbTest", [0.1, 0.2], limit=3)
    assert rows[0]["similarity"] == 0.75
    assert rows[0]["content"] == "连接池超时排查"
    query = calls[0]["body"]["query"]
    assert "nearVector" in query
    assert "limit: 3" in query


def test_delete_by_doc_builds_filter(mock_weaviate):
    calls, responses = mock_weaviate
    responses.append(httpx.Response(200, json={"results": {"successful": 2}}))
    deleted = weaviate_store.delete_by_doc("KbTest", "doc-1")
    assert deleted == 2
    body = calls[0]["body"]["match"]
    assert body["class"] == "KbTest"
    assert body["where"]["path"] == ["doc_id"]
    assert body["where"]["valueText"] == "doc-1"


def test_http_error_is_readable(mock_weaviate):
    calls, responses = mock_weaviate
    responses.append(
        httpx.Response(
            422, json={"error": [{"message": "class name already exists"}]}
        )
    )
    with pytest.raises(weaviate_store.VectorStoreError) as exc:
        weaviate_store._request("POST", "/v1/schema", json={})
    assert "class name already exists" in str(exc.value)
