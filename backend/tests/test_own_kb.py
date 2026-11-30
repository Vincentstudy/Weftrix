"""平台自有知识库测试：增删改查、文档入库、切片、检索与 Agent 复用。"""
from __future__ import annotations

import asyncio
import io
import json
import threading
import zipfile

import httpx
import pytest

DOC = """# 支付服务排障手册

## 连接池耗尽
支付服务出现 数据库连接池 超时时，先检查 hikari 最大连接数与慢 SQL，
再确认是否存在未提交事务导致连接泄漏。

## 限流策略
网关对 /pay 接口限制为 200 QPS，超限返回 429，需要先降级再重试。
"""

NOTE = "示例公司的运维值班电话是 400-800-1234，值班时间为每天 09:00 到 21:00。"


def _create_kb(client: httpx.Client, name: str) -> dict:
    resp = client.post("/api/kb", json={"name": name, "description": "测试知识库", "enabled": True})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _upload(client: httpx.Client, kb_id: str, filename: str, content: str, title: str = "") -> dict:
    resp = client.post(
        f"/api/kb/{kb_id}/documents",
        files={"file": (filename, content.encode("utf-8"), "text/markdown")},
        data={"title": title},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_own_kb_crud_and_duplicate(client):
    kb = _create_kb(client, "支付排障知识库")
    assert kb["name"] == "支付排障知识库"
    assert kb["document_count"] == 0

    resp = client.post("/api/kb", json={"name": "支付排障知识库", "description": ""})
    assert resp.status_code == 400

    listed = client.get("/api/kb").json()
    assert any(row["id"] == kb["id"] for row in listed["knowledge_bases"])

    resp = client.put(f"/api/kb/{kb['id']}", json={"name": "支付排障知识库 v2", "description": "更新"})
    assert resp.status_code == 200
    assert resp.json()["name"] == "支付排障知识库 v2"
    assert resp.json()["enabled"] is True

    _upload(client, kb["id"], "pay.md", DOC, title="支付排障手册")
    detail = client.get("/api/kb").json()
    row = next(item for item in detail["knowledge_bases"] if item["id"] == kb["id"])
    assert row["document_count"] == 1
    assert row["chunk_count"] >= 1

    assert client.delete(f"/api/kb/{kb['id']}").status_code == 200
    assert client.get(f"/api/kb/{kb['id']}/documents").status_code == 404


def test_own_kb_upload_chunks_and_search(client):
    kb = _create_kb(client, "排障检索库")
    doc = _upload(client, kb["id"], "pay.md", DOC, title="支付排障手册")
    assert doc["chunk_count"] >= 1
    assert doc["char_count"] > 50
    assert doc["status"] == "ready"

    chunks = client.get(f"/api/kb/documents/{doc['id']}/chunks").json()
    assert chunks["total"] >= 1
    assert chunks["chunks"][0]["ordinal"] == 1

    resp = client.post("/api/kb/search", json={"question": "数据库连接池超时怎么排查", "kb_ids": [kb["id"]]})
    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert result["hits"], "中文检索应有命中"
    hit = result["hits"][0]
    assert "连接池" in hit["content"]
    assert 0 < hit["score"] <= 1
    assert hit["doc_title"] == "支付排障手册"
    assert hit["matched_terms"]

    # 指定不存在的知识库：不应报错，返回空命中
    empty = client.post("/api/kb/search", json={"question": "连接池", "kb_ids": ["not-exists"]}).json()
    assert empty["hits"] == []


def test_own_kb_search_excludes_unrelated_and_respects_enabled(client):
    kb = _create_kb(client, "知识库启用开关")
    _upload(client, kb["id"], "note.txt", NOTE, title="值班信息")

    hit = client.post("/api/kb/search", json={"question": "值班电话是多少"}).json()
    assert any(item["kb_id"] == kb["id"] for item in hit["hits"])

    client.put(f"/api/kb/{kb['id']}", json={"name": "知识库启用开关", "description": "", "enabled": False})
    disabled = client.post("/api/kb/search", json={"question": "值班电话是多少"}).json()
    assert all(item["kb_id"] != kb["id"] for item in disabled["hits"])
    client.put(f"/api/kb/{kb['id']}", json={"name": "知识库启用开关", "description": "", "enabled": True})

    # 删除文档后切片一并清理
    docs = client.get(f"/api/kb/{kb['id']}/documents").json()["documents"]
    assert client.delete(f"/api/kb/documents/{docs[0]['id']}").status_code == 200
    after = client.get(f"/api/kb/{kb['id']}/documents").json()
    assert after["total"] == 0
    assert client.post("/api/kb/search", json={"question": "值班电话"}).json()["hits"] == []


def test_own_kb_rejects_unsupported_and_empty(client):
    kb = _create_kb(client, "格式校验库")
    resp = client.post(
        f"/api/kb/{kb['id']}/documents",
        files={"file": ("a.exe", b"MZ\x90\x00", "application/octet-stream")},
    )
    assert resp.status_code == 400
    assert "不支持" in resp.json()["detail"]

    resp = client.post(
        f"/api/kb/{kb['id']}/documents",
        files={"file": ("empty.txt", b"   ", "text/plain")},
    )
    assert resp.status_code == 400


def test_own_kb_bound_to_agent_scope(client):
    from app.core.platform_capabilities import kb_list_datasets, kb_search, kb_scope

    kb = _create_kb(client, "Agent 绑定库")
    _upload(client, kb["id"], "pay.md", DOC, title="支付排障手册")

    datasets = kb_list_datasets({})
    assert any(row["id"] == f"own:{kb['id']}" for row in datasets)

    # 设置页的「可绑定数据集」同样包含自有知识库
    saved = client.get("/api/knowledge-base/datasets")
    assert saved.status_code == 200, saved.text
    assert any(row["id"] == f"own:{kb['id']}" for row in saved.json()["datasets"])

    with kb_scope(f"own:{kb['id']}", "[自有] Agent 绑定库"):
        hits = kb_search({"question": "限流策略是多少 QPS"})
    assert hits and hits[0]["dataset"] == "[自有] Agent 绑定库"
    assert "知识库：%s" % hits[0]["dataset"] in hits[0]["content"]


def test_own_kb_scope_isolation_and_top_k(client):
    kb_a = _create_kb(client, "范围库 A")
    kb_b = _create_kb(client, "范围库 B")
    _upload(client, kb_a["id"], "pay.md", DOC, title="支付排障手册")
    _upload(client, kb_b["id"], "note.txt", NOTE, title="值班信息")

    # 指定 B 库检索，不应混入 A 库内容
    scoped = client.post("/api/kb/search", json={"question": "值班电话是多少", "kb_ids": [kb_b["id"]]}).json()
    assert scoped["hits"]
    assert all(hit["kb_id"] == kb_b["id"] for hit in scoped["hits"])

    # 不指定范围时两个库都能命中
    hit_a = client.post("/api/kb/search", json={"question": "连接池超时排查"}).json()
    assert any(hit["kb_id"] == kb_a["id"] for hit in hit_a["hits"])

    # top_k 生效
    one = client.post("/api/kb/search", json={"question": "连接池超时排查", "top_k": 1}).json()
    assert len(one["hits"]) <= 1

    assert client.delete(f"/api/kb/{kb_a['id']}").status_code == 200
    assert client.delete(f"/api/kb/{kb_b['id']}").status_code == 200


def test_own_kb_chunk_pagination(client):
    kb = _create_kb(client, "长文档切片库")
    paragraphs = [f"第 {i} 段：数据库连接池参数需要结合业务并发量调整。" for i in range(1, 121)]
    doc = _upload(client, kb["id"], "long.md", "\n\n".join(paragraphs), title="长文档")
    assert doc["chunk_count"] > 2

    limited = client.get(f"/api/kb/documents/{doc['id']}/chunks?limit=2").json()
    assert len(limited["chunks"]) == 2
    assert [row["ordinal"] for row in limited["chunks"]] == [1, 2]

    full = client.get(f"/api/kb/documents/{doc['id']}/chunks").json()
    assert full["total"] == doc["chunk_count"]
    ordinals = [row["ordinal"] for row in full["chunks"]]
    assert ordinals == sorted(ordinals)

    assert client.delete(f"/api/kb/{kb['id']}").status_code == 200


def test_own_kb_parses_docx(client):
    docx_module = pytest.importorskip("docx", reason="未安装 python-docx")
    buffer = io.BytesIO()
    document = docx_module.Document()
    document.add_heading("缓存击穿处理", level=1)
    document.add_paragraph("缓存击穿时使用互斥锁重建缓存，并对空值设置短过期时间。")
    document.save(buffer)

    kb = _create_kb(client, "办公文档解析库")
    resp = client.post(
        f"/api/kb/{kb['id']}/documents",
        files={
            "file": (
                "cache.docx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"title": "缓存排障"},
    )
    assert resp.status_code == 200, resp.text
    doc = resp.json()
    assert doc["chunk_count"] >= 1
    assert doc["status"] == "ready"

    hits = client.post("/api/kb/search", json={"question": "缓存击穿怎么处理", "kb_ids": [kb["id"]]}).json()["hits"]
    assert hits
    assert "互斥锁" in hits[0]["content"]
    assert client.delete(f"/api/kb/{kb['id']}").status_code == 200


def test_own_kb_requires_permission(client, base_url):
    resp = client.post(
        "/api/rbac/users",
        json={
            "username": "no_kb_user",
            "password": "pass1234",
            "display_name": "no_kb_user",
            "phone": "",
            "role_ids": [],
        },
    )
    assert resp.status_code == 201, resp.text
    with httpx.Client(base_url=base_url, timeout=10) as anon:
        token = anon.post(
            "/api/auth/login", json={"username": "no_kb_user", "password": "pass1234"}
        ).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert anon.get("/api/kb", headers=headers).status_code == 403
        assert anon.post("/api/kb", headers=headers, json={"name": "越权库"}).status_code == 403


def test_own_kb_chunk_settings_and_parser_engine(client):
    meta = client.get("/api/kb/meta").json()
    assert {item["value"] for item in meta["parser_engines"]} == {"builtin", "deep"}
    assert meta["parser_engine_default"] == "builtin"
    assert {item["value"] for item in meta["chunk_strategies"]} == {"auto", "fixed"}
    assert "\n\n" in meta["separators"]
    builtin = next(item for item in meta["parser_engines"] if item["value"] == "builtin")
    deep = next(item for item in meta["parser_engines"] if item["value"] == "deep")
    assert "pdf" in builtin["file_types"] and "docx" in builtin["file_types"]
    assert deep["file_types"] == ["pdf"]

    kb = client.post(
        "/api/kb",
        json={
            "name": "分块设置库",
            "chunk_size": 200,
            "chunk_overlap": 20,
            "chunk_strategy": "auto",
            "separators": ["\n\n", "。"],
            "parser_engine": "builtin",
            "parser_engine_rules": [{"file_types": ["PDF", ".Md"], "engine": "deep"}],
        },
    )
    assert kb.status_code == 200, kb.text
    kb = kb.json()
    assert kb["chunk_size"] == 200
    assert kb["chunk_overlap"] == 20
    assert kb["chunk_strategy"] == "auto"
    assert kb["parser_engine"] == "builtin"
    assert kb["separators"] == ["\n\n", "。"]
    # 扩展名统一去点小写，规则按文件类型生效
    assert kb["parser_engine_rules"] == [{"file_types": ["pdf", "md"], "engine": "deep"}]

    long_text = "\n\n".join(
        f"第 {i} 段：数据库连接池参数需要结合业务并发量调整。" for i in range(1, 61)
    )
    # 未显式指定引擎时按知识库规则解析 .md
    ruled = client.post(
        f"/api/kb/{kb['id']}/documents",
        files={"file": ("ruled.md", long_text.encode("utf-8"), "text/markdown")},
        data={"chunk_size": "120", "chunk_overlap": "10"},
    )
    assert ruled.status_code == 200, ruled.text
    assert ruled.json()["parser_engine"] == "deep"

    # 单次上传显式指定引擎时优先于知识库规则
    overridden = client.post(
        f"/api/kb/{kb['id']}/documents",
        files={"file": ("chunk.md", long_text.encode("utf-8"), "text/markdown")},
        data={
            "chunk_size": "120",
            "chunk_overlap": "10",
            "chunk_strategy": "fixed",
            "separators": json.dumps(["。"], ensure_ascii=False),
            "parser_engine": "builtin",
        },
    )
    assert overridden.status_code == 200, overridden.text
    doc = overridden.json()
    assert doc["chunk_size"] == 120
    assert doc["chunk_overlap"] == 10
    assert doc["chunk_strategy"] == "fixed"
    assert doc["parser_engine"] == "builtin"
    assert doc["chunk_count"] > 1

    chunks = client.get(f"/api/kb/documents/{doc['id']}/chunks").json()["chunks"]
    assert chunks
    assert max(len(item["content"]) for item in chunks) <= 120

    # 清空规则后，未配置的文件类型回退内置解析（历史 parser_engine=deep 不再影响路由）
    updated = client.put(
        f"/api/kb/{kb['id']}",
        json={
            "name": "分块设置库",
            "chunk_size": 300,
            "chunk_overlap": 30,
            "chunk_strategy": "auto",
            "separators": ["\n"],
            "parser_engine": "deep",
            "parser_engine_rules": [],
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["parser_engine"] == "deep"
    assert updated.json()["parser_engine_rules"] == []
    defaulted = client.post(
        f"/api/kb/{kb['id']}/documents",
        files={"file": ("default.txt", NOTE.encode("utf-8"), "text/plain")},
    )
    assert defaulted.status_code == 200, defaulted.text
    assert defaulted.json()["chunk_size"] == 300
    assert defaulted.json()["parser_engine"] == "builtin"

    # 边界与枚举校验
    invalid = client.post(
        f"/api/kb/{kb['id']}/documents",
        files={"file": ("bad.txt", NOTE.encode("utf-8"), "text/plain")},
        data={"chunk_size": "50"},
    )
    assert invalid.status_code == 400
    assert "分块大小" in invalid.json()["detail"]

    invalid = client.post(
        f"/api/kb/{kb['id']}/documents",
        files={"file": ("bad.txt", NOTE.encode("utf-8"), "text/plain")},
        data={"parser_engine": "unknown"},
    )
    assert invalid.status_code == 400
    assert "解析引擎" in invalid.json()["detail"]

    assert client.delete(f"/api/kb/{kb['id']}").status_code == 200


def test_own_kb_parser_engine_rule_resolution():
    """按文件类型匹配解析规则；未配置或未知类型统一回退内置解析。"""
    from app.core.own_kb import (
        normalize_parser_rules,
        resolve_parser_engine,
    )

    rules = normalize_parser_rules(
        [
            {"file_types": ["PDF", ".docx"], "engine": "deep"},
            {"file_types": ["pdf", "exe"], "engine": "builtin"},
        ]
    )
    assert rules == [{"file_types": ["pdf", "docx"], "engine": "deep"}]
    assert resolve_parser_engine("手册.PDF", rules) == "deep"
    assert resolve_parser_engine("说明.docx", rules) == "deep"
    assert resolve_parser_engine("readme.md", rules) == "builtin"
    assert resolve_parser_engine("readme.md", []) == "builtin"
    # 显式指定优先，auto 视为跟随知识库规则
    assert resolve_parser_engine("手册.pdf", rules, "builtin") == "builtin"
    assert resolve_parser_engine("手册.pdf", rules, "auto") == "deep"
    assert resolve_parser_engine("手册.pdf", rules, "") == "deep"


def test_own_kb_legacy_document_null_separators():
    """存量文档迁移后新增列为 NULL，序列化需回落默认值（回归 500）。"""
    from app.schemas import OwnKnowledgeDocumentOut

    row = OwnKnowledgeDocumentOut.model_validate(
        {
            "id": "doc-legacy",
            "kb_id": "kb-legacy",
            "title": "存量文档",
            "separators": None,
            "chunk_size": None,
            "chunk_overlap": None,
            "chunk_strategy": None,
            "parser_engine": None,
        }
    )
    assert row.separators == []
    assert row.chunk_size == 600
    assert row.chunk_overlap == 80
    assert row.chunk_strategy == "auto"
    assert row.parser_engine == "auto"


def test_webpage_to_text_uses_main_content_only():
    """网页入库只取 main/article 正文，过滤导航、侧边栏与页脚。"""
    from app.core.own_kb import webpage_to_text

    html = """
    <html><head><title>配置说明</title></head><body>
      <nav>产品导航 首页 文档</nav>
      <main><h1>日志与元数据</h1><p>正文参数说明 log_roll_size_mb。</p></main>
      <footer>版权所有 页脚</footer>
    </body></html>
    """
    text = webpage_to_text(html)
    assert "日志与元数据" in text
    assert "log_roll_size_mb" in text
    assert "产品导航" not in text
    assert "版权所有" not in text

    # 没有 main/article 时回退整页解析，保证普通网页仍可入库
    fallback = webpage_to_text("<html><body><p>普通正文</p></body></html>")
    assert "普通正文" in fallback


def test_tokenize_splits_identifier_compounds():
    """标识符保留完整词，同时拆分子词，便于按页面 slug 检索。"""
    from app.core.own_kb import tokenize

    tokens = tokenize("log_server_meta FE_parameters")
    for expected in ("log_server_meta", "server", "meta", "fe_parameters", "parameters"):
        assert expected in tokens



def test_deep_pdf_layout_orders_two_columns():
    """深度解析：页眉 → 左栏 → 右栏 → 页脚，避免多栏内容按行交错。"""
    from app.core.own_kb import _order_pdf_blocks

    header = (50.0, 40.0, 545.0, 60.0, "K8s 运维手册")
    left = [
        (50.0, 100.0 + 20 * i, 240.0, 112.0 + 20 * i, f"左栏第{i + 1}行") for i in range(5)
    ]
    right = [
        (330.0, 103.0 + 20 * i, 520.0, 115.0 + 20 * i, f"右栏第{i + 1}行") for i in range(5)
    ]
    footer = (50.0, 800.0, 545.0, 815.0, "第 1 页 共 1 页")

    ordered = [item[4] for item in _order_pdf_blocks([*left, *right, footer, header], 595.0, 842.0)]

    assert ordered == [
        "K8s 运维手册",
        *[f"左栏第{i}行" for i in range(1, 6)],
        *[f"右栏第{i}行" for i in range(1, 6)],
        "第 1 页 共 1 页",
    ]


def _create_model(client: httpx.Client, name: str, model: str) -> dict:
    resp = client.post(
        "/api/models",
        json={
            "name": name,
            "provider": "custom",
            "model": model,
            "base_url": "https://vlm.example.invalid/v1",
            "api_key": "test-key",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_vision_model_detection():
    """视觉模型识别：图像理解模型可选，纯生成模型与文本模型排除。"""
    from app.core.vlm import is_vision_model

    assert is_vision_model("qwen2.5-vl-7b")
    assert is_vision_model("gpt-4o")
    assert is_vision_model("glm-4v")
    assert is_vision_model("llava-1.6")
    assert not is_vision_model("deepseek-v4-flash")
    assert not is_vision_model("flux-1-schnell")
    assert not is_vision_model("stable-diffusion-xl")


def test_extract_images_from_docx_with_dedupe_and_size_filter():
    """docx 内嵌图片抽取：过滤小图标、按内容去重。"""
    from app.core.own_kb import extract_images

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/media/image1.png", b"\x89PNG\r\n\x1a\n" + b"a" * 4096)
        archive.writestr("word/media/image2.jpeg", b"\xff\xd8\xff" + b"b" * 4096)
        archive.writestr("word/media/image3.png", b"\x89PNG\r\n\x1a\n" + b"a" * 4096)
        archive.writestr("word/media/icon.png", b"\x89PNG\r\n\x1a\n")
        archive.writestr("word/document.xml", b"<w:document/>")

    images = extract_images("manual.docx", buffer.getvalue())
    assert len(images) == 2
    assert [mime for _, mime in images] == ["image/png", "image/jpeg"]


def test_vlm_describe_image_calls_openai_compatible_endpoint():
    """视觉模型调用协议：OpenAI 兼容 chat/completions + data URI 图片。"""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from app.core import vlm as vlm_module
    from app.models import ModelConfig

    captured: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - http.server 约定
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            captured.update(
                {
                    "path": self.path,
                    "auth": self.headers.get("Authorization"),
                    "body": body,
                }
            )
            payload = json.dumps(
                {"choices": [{"message": {"content": "图片描述的测试结果"}}]}
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):  # noqa: D102 - 静默测试日志
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        model = ModelConfig(
            name="vlm-unit",
            provider="custom",
            model="qwen2.5-vl-7b",
            base_url=f"http://127.0.0.1:{server.server_port}/v1",
            api_key="sk-test",
        )
        result = asyncio.run(
            vlm_module.describe_image(model, b"\x89PNG-test", "image/png")
        )
    finally:
        server.shutdown()
        thread.join(timeout=5)

    assert result == "图片描述的测试结果"
    assert captured["path"] == "/v1/chat/completions"
    assert captured["auth"] == "Bearer sk-test"
    body = captured["body"]
    assert body["model"] == "qwen2.5-vl-7b"
    assert body["stream"] is False
    content = body["messages"][0]["content"]
    assert content[0]["type"] == "text"
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_own_kb_multimodal_meta_and_validation(client):
    """多模态配置：meta 下发视觉模型，开启时必须选择合法的视觉模型。"""
    meta = client.get("/api/kb/meta").json()
    assert {".png", ".jpg", ".jpeg", ".webp"} <= set(meta["image_extensions"])
    assert meta["max_images"] == 20

    vision = _create_model(client, "多模态视觉模型-校验", "qwen2.5-vl-7b")
    text_model = _create_model(client, "多模态文本模型-校验", "deepseek-v4-flash")

    models = client.get("/api/kb/meta").json()["vision_models"]
    ids = {row["id"] for row in models}
    assert vision["id"] in ids
    assert text_model["id"] not in ids

    missing = client.post("/api/kb", json={"name": "多模态缺少模型", "enable_multimodal": True})
    assert missing.status_code == 400
    assert "视觉模型" in missing.json()["detail"]

    wrong = client.post(
        "/api/kb",
        json={
            "name": "多模态模型错误",
            "enable_multimodal": True,
            "vlm_model_id": text_model["id"],
        },
    )
    assert wrong.status_code == 400
    assert "不支持图像理解" in wrong.json()["detail"]

    created = client.post(
        "/api/kb",
        json={
            "name": "多模态知识库-校验",
            "enable_multimodal": True,
            "vlm_model_id": vision["id"],
        },
    )
    assert created.status_code == 200, created.text
    kb = created.json()
    assert kb["enable_multimodal"] is True
    assert kb["vlm_model_id"] == vision["id"]
    assert kb["vlm_model"] == "qwen2.5-vl-7b"

    # 关闭多模态后不应再保留视觉模型
    closed = client.put(
        f"/api/kb/{kb['id']}",
        json={"name": "多模态知识库-校验", "enable_multimodal": False},
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["enable_multimodal"] is False
    assert closed.json()["vlm_model_id"] == ""
    assert closed.json()["vlm_model"] == ""

    assert client.delete(f"/api/kb/{kb['id']}").status_code == 200


def test_own_kb_multimodal_image_upload(client, monkeypatch):
    """开启多模态后直接上传图片：视觉模型生成描述并随切片入库。"""
    from app.core import vlm as vlm_module

    vision = _create_model(client, "多模态视觉模型-图片", "qwen2.5-vl-7b")
    image_bytes = b"\x89PNG\r\n\x1a\n" + b"0" * 4096

    kb = _create_kb(client, "图片直传库")
    refused = client.post(
        f"/api/kb/{kb['id']}/documents",
        files={"file": ("chart.png", image_bytes, "image/png")},
    )
    assert refused.status_code == 400
    assert "未开启多模态" in refused.json()["detail"]

    enabled = client.put(
        f"/api/kb/{kb['id']}",
        json={
            "name": "图片直传库",
            "enable_multimodal": True,
            "vlm_model_id": vision["id"],
        },
    )
    assert enabled.status_code == 200, enabled.text

    async def fake_describe(model, payload, mime, timeout=60.0):
        assert mime == "image/png"
        return "这是一张接口 QPS 趋势图，12:00 达到峰值 250，随后回落。"

    monkeypatch.setattr(vlm_module, "describe_image", fake_describe)
    uploaded = client.post(
        f"/api/kb/{kb['id']}/documents",
        files={"file": ("chart.png", image_bytes, "image/png")},
    )
    assert uploaded.status_code == 200, uploaded.text
    doc = uploaded.json()
    assert doc["image_count"] == 1
    assert doc["filename"] == "chart.png"

    chunks = client.get(f"/api/kb/documents/{doc['id']}/chunks").json()["chunks"]
    assert any("[图片 1 描述]" in row["content"] for row in chunks)

    async def failing_describe(model, payload, mime, timeout=60.0):
        raise vlm_module.VlmError("模拟视觉模型调用失败")

    monkeypatch.setattr(vlm_module, "describe_image", failing_describe)
    failed = client.post(
        f"/api/kb/{kb['id']}/documents",
        files={"file": ("chart.png", image_bytes, "image/png")},
    )
    assert failed.status_code == 400
    assert "图片解析失败" in failed.json()["detail"]

    assert client.delete(f"/api/kb/{kb['id']}").status_code == 200


def test_own_kb_pdf_parser_engine(client):
    fitz = pytest.importorskip("fitz", reason="未安装 PyMuPDF")
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Kubernetes pod restart: check events and exit code first.")
    pdf_bytes = pdf.tobytes()
    pdf.close()

    kb = client.post(
        "/api/kb",
        json={
            "name": "PDF 解析库",
            "parser_engine_rules": [{"file_types": ["pdf"], "engine": "deep"}],
        },
    ).json()
    # 命中 pdf→deep 规则时，未显式指定引擎的 PDF 使用深度解析
    resp = client.post(
        f"/api/kb/{kb['id']}/documents",
        files={"file": ("guide.pdf", pdf_bytes, "application/pdf")},
    )
    assert resp.status_code == 200, resp.text
    doc = resp.json()
    assert doc["parser_engine"] == "deep"
    assert doc["char_count"] > 0
    assert doc["chunk_count"] >= 1

    # 显式指定内置解析优先于规则，内置引擎同样支持 PDF
    resp = client.post(
        f"/api/kb/{kb['id']}/documents",
        files={"file": ("guide-builtin.pdf", pdf_bytes, "application/pdf")},
        data={"parser_engine": "builtin", "chunk_size": "200"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["parser_engine"] == "builtin"
    assert resp.json()["char_count"] > 0

    hits = client.post(
        "/api/kb/search", json={"question": "pod restart exit code", "kb_ids": [kb["id"]]}
    ).json()["hits"]
    assert hits
    assert client.delete(f"/api/kb/{kb['id']}").status_code == 200
