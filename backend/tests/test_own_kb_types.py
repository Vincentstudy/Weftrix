"""自有知识库：类型（文档/问答）、嵌入模型选择与检索测试。"""
from __future__ import annotations

import uuid


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _create_kb(client, name: str, kb_type: str = "document", embedding_model_id: str = "") -> dict:
    resp = client.post(
        "/api/kb",
        json={
            "name": name,
            "description": "自动化测试知识库",
            "enabled": True,
            "kb_type": kb_type,
            "embedding_model_id": embedding_model_id,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_meta_exposes_kb_types_and_vector_state(client):
    resp = client.get("/api/kb/meta")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert [item["value"] for item in data["kb_types"]] == ["document", "qa"]
    assert data["kb_types"][0]["label"] == "文档类型"
    assert data["kb_types"][1]["label"] == "问答类型"
    # 测试环境显式关闭向量库，接口应给出可读的降级说明而不是报错
    assert data["vector"]["enabled"] is False
    assert data["vector"]["ok"] is False
    assert "未配置向量库" in data["vector"]["message"] or "关键词" in data["vector"]["message"]
    assert isinstance(data["embedding_models"], list)


def test_create_qa_kb_and_block_document_upload(client):
    name = _unique("qa")
    kb = _create_kb(client, name, "qa")
    assert kb["kb_type"] == "qa"
    assert kb["kb_type_label"] == "问答类型"
    assert kb["qa_count"] == 0

    resp = client.post(
        f"/api/kb/{kb['id']}/documents",
        files={"file": ("qa.txt", b"qa doc should be rejected", "text/plain")},
    )
    assert resp.status_code == 400
    assert "问答类型" in resp.json()["detail"]

    # 问答接口对文档类型知识库同样要拦截
    doc_kb = _create_kb(client, _unique("doc"))
    resp = client.post(f"/api/kb/{doc_kb['id']}/qa-pairs", json={"question": "q", "answer": "a"})
    assert resp.status_code == 400
    assert "文档类型" in resp.json()["detail"]

    client.delete(f"/api/kb/{kb['id']}")
    client.delete(f"/api/kb/{doc_kb['id']}")


def test_qa_crud_and_keyword_search(client):
    kb = _create_kb(client, _unique("qa"), "qa")
    kb_id = kb["id"]

    created = client.post(
        f"/api/kb/{kb_id}/qa-pairs",
        json={
            "question": "数据库连接池超时应该怎么排查？",
            "answer": "先看连接池活跃数与最大连接数，再检查慢 SQL 与网络抖动。",
        },
    )
    assert created.status_code == 200, created.text
    pair = created.json()
    assert pair["question"].startswith("数据库连接池")

    listed = client.get(f"/api/kb/{kb_id}/qa-pairs").json()
    assert listed["total"] == 1
    assert listed["qa_pairs"][0]["answer"].startswith("先看连接池")

    updated = client.put(
        f"/api/kb/qa-pairs/{pair['id']}",
        json={"question": "数据库连接池耗尽如何扩容？", "answer": "提升最大连接数并排查连接泄漏。"},
    )
    assert updated.status_code == 200, updated.text

    searched = client.post(
        "/api/kb/search",
        json={"question": "连接池耗尽怎么办", "kb_ids": [kb_id], "top_k": 5},
    )
    assert searched.status_code == 200, searched.text
    result = searched.json()
    assert result["mode"] == "keyword"
    assert result["hits"], "问答类型知识库应命中问答对"
    hit = result["hits"][0]
    assert hit["kb_type"] == "qa"
    assert hit["question"] == "数据库连接池耗尽如何扩容？"
    assert hit["content"] == "提升最大连接数并排查连接泄漏。"
    assert hit["doc_title"].startswith("数据库连接池")

    kb_detail = next(
        row for row in client.get("/api/kb").json()["knowledge_bases"] if row["id"] == kb_id
    )
    assert kb_detail["qa_count"] == 1

    deleted = client.delete(f"/api/kb/qa-pairs/{pair['id']}")
    assert deleted.status_code == 200
    assert client.get(f"/api/kb/{kb_id}/qa-pairs").json()["total"] == 0

    client.delete(f"/api/kb/{kb_id}")


def test_document_upload_without_embedding_falls_back_to_keyword(client):
    kb = _create_kb(client, _unique("doc"))
    kb_id = kb["id"]
    content = "Kafka 消费积压时先看分区滞后量，再扩容消费者并检查下游超时。".encode()
    resp = client.post(
        f"/api/kb/{kb_id}/documents",
        files={"file": ("kafka.txt", content, "text/plain")},
    )
    assert resp.status_code == 200, resp.text
    doc = resp.json()
    assert doc["chunk_count"] >= 1
    # 未选择嵌入模型 / 未配置向量库时应明确标记为跳过而不是失败
    assert doc["vector_status"] == "skipped"
    assert doc["vector_error"]

    searched = client.post(
        "/api/kb/search",
        json={"question": "Kafka 消费积压怎么处理", "kb_ids": [kb_id]},
    )
    assert searched.status_code == 200, searched.text
    result = searched.json()
    assert result["mode"] == "keyword"
    assert result["hits"][0]["kb_type"] == "document"
    assert "Kafka" in result["hits"][0]["content"]

    client.delete(f"/api/kb/{kb_id}")


def test_embedding_model_selection_and_validation(client):
    model_name = _unique("embed")
    created = client.post(
        "/api/models",
        json={
            "name": model_name,
            "provider": "dashscope",
            "model": "text-embedding-v3",
            "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "api_key": "sk-test-embedding",
        },
    )
    assert created.status_code in (200, 201), created.text
    model = created.json()

    listed = client.get("/api/kb/embedding-models")
    assert listed.status_code == 200
    ids = [row["id"] for row in listed.json()]
    assert model["id"] in ids

    kb = _create_kb(client, _unique("vec"), "document", model["id"])
    assert kb["embedding_model_id"] == model["id"]
    assert kb["embedding_model"] == "text-embedding-v3"
    # 已选嵌入模型但向量库未配置：has_vector 取决于向量库开关
    assert kb["has_vector"] is False

    # 非嵌入模型不允许作为向量化模型
    chat_model = client.post(
        "/api/models",
        json={"name": _unique("chat"), "provider": "openai", "model": "gpt-4o-mini"},
    ).json()
    resp = client.post(
        "/api/kb",
        json={
            "name": _unique("bad"),
            "enabled": True,
            "kb_type": "document",
            "embedding_model_id": chat_model["id"],
        },
    )
    assert resp.status_code == 400
    assert "不是嵌入模型" in resp.json()["detail"]

    client.delete(f"/api/kb/{kb['id']}")


def test_kb_type_and_embedding_change_blocked_with_content(client):
    kb = _create_kb(client, _unique("lock"), "qa")
    client.post(f"/api/kb/{kb['id']}/qa-pairs", json={"question": "值班电话是多少", "answer": "400-000-0000"})

    resp = client.put(
        f"/api/kb/{kb['id']}",
        json={
            "name": kb["name"],
            "description": kb["description"],
            "enabled": True,
            "kb_type": "document",
            "embedding_model_id": "",
        },
    )
    assert resp.status_code == 400
    assert "不能修改类型" in resp.json()["detail"]

    client.delete(f"/api/kb/{kb['id']}")
