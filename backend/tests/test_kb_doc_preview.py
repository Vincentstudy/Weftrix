"""知识库文档原格式在线预览测试：上传保留原文 → 预览/下载接口 → 历史文档退回切片。"""
from __future__ import annotations

import io
import json

from app.config import settings

from test_kb_prefetch import _create_kb


_PDF_BODY = [
    "K8s Cluster Architecture",
    "Control plane: kube-apiserver, etcd, kube-scheduler,",
    "kube-controller-manager. Workers run kubelet and kube-proxy.",
    "Network: Calico CNI. Storage: Ceph RBD.",
]


def _make_pdf(lines: list[str]) -> bytes:
    """用 PyMuPDF 生成真实 PDF（上传/重建时服务端会解析抽文本）。

    注意：默认 helv 字体无法编码中文，正文必须使用 ASCII 文本，否则抽取为乱码。
    """
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    for index, line in enumerate(lines):
        page.insert_text((72, 100 + index * 20), line, fontsize=14 if index == 0 else 12)
    return doc.tobytes()


def _make_docx(title: str, body: str) -> bytes:
    """用 python-docx 生成真实 Word 文档。"""
    import docx

    doc = docx.Document()
    doc.add_heading(title, level=1)
    doc.add_paragraph(body)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _upload(client, kb_id: str, filename: str, data: bytes, mime: str) -> dict:
    resp = client.post(
        f"/api/kb/{kb_id}/documents",
        files={"file": (filename, data, mime)},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _create_doc_with_pdf(client, name: str = "原格式预览库") -> dict:
    kb = _create_kb(client, name)
    doc = _upload(
        client, kb["id"], "K8s 运维手册 (1).pdf", _make_pdf(_PDF_BODY), "application/pdf"
    )
    return {"kb": kb, "doc": doc}


def test_pdf_upload_keeps_original_and_previews(client):
    """上传 PDF 保留原文：预览返回 pdf 元数据，原文接口返回真实 PDF 字节。"""
    created = _create_doc_with_pdf(client)
    doc_id = created["doc"]["id"]

    preview = client.get(f"/api/kb/documents/{doc_id}/preview")
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["kind"] == "pdf"
    assert body["filename"] == "K8s 运维手册 (1).pdf"
    assert body["doc_id"] == doc_id
    assert body["size"] > 0

    raw = client.get(f"/api/kb/documents/{doc_id}/file")
    assert raw.status_code == 200, raw.text
    assert raw.headers["content-type"].startswith("application/pdf")
    assert raw.content.startswith(b"%PDF")


def test_word_upload_previews_as_html(client):
    """上传 Word：预览接口转成受限 HTML（标题/正文），原文接口 MIME 正确。"""
    kb = _create_kb(client, "原格式预览 Word 库")
    doc = _upload(
        client,
        kb["id"],
        "巡检报告.docx",
        _make_docx("巡检报告", "本季度集群运行平稳，无重大告警。"),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )

    preview = client.get(f"/api/kb/documents/{doc['id']}/preview")
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["kind"] == "word"
    assert "巡检报告" in body["html"]
    assert "运行平稳" in body["html"]
    assert "<script>" not in body["html"]

    raw = client.get(f"/api/kb/documents/{doc['id']}/file")
    assert raw.status_code == 200
    # content_type 入库被截断到 64 字符，此处按扩展名兜底返回完整 MIME
    assert raw.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )


def test_preview_without_original_file_returns_404(client):
    """历史入库文档没有原文：预览与原文接口都返回 404，前端退回切片预览。"""
    kb = _create_kb(client, "无原文库")
    doc = _upload(client, kb["id"], "legacy.md", "# 旧文档\n历史入库内容", "text/markdown")

    # 模拟历史文档：原文存储功能上线前未保留文件
    from pathlib import Path

    stored = Path(settings.kb_files_dir) / f"{doc['id']}.md"
    assert stored.exists()
    stored.unlink()

    preview = client.get(f"/api/kb/documents/{doc['id']}/preview")
    assert preview.status_code == 404
    assert "未保留原始文件" in preview.json()["detail"]

    raw = client.get(f"/api/kb/documents/{doc['id']}/file")
    assert raw.status_code == 404


def test_resolve_kb_document(client):
    """按知识库名 + 文档名反查 doc_id：兼容 kb_sources 未带 doc_id 的历史消息。"""
    created = _create_doc_with_pdf(client, "反查文档库")
    kb_name = created["kb"]["name"]

    # source 落库的是 doc_title 或 filename，两种名字都应能解析
    resp = client.get(
        "/api/kb/preview/resolve",
        params={"dataset": f"[自有] {kb_name}", "filename": "K8s 运维手册 (1).pdf"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["doc_id"] == created["doc"]["id"]

    missing = client.get(
        "/api/kb/preview/resolve", params={"dataset": f"[自有] {kb_name}", "filename": "不存在.pdf"}
    )
    assert missing.status_code == 404

    unknown_kb = client.get(
        "/api/kb/preview/resolve", params={"dataset": "[自有] 没有这个库", "filename": "x.pdf"}
    )
    assert unknown_kb.status_code == 404


def test_delete_document_cleans_original_file(client):
    """删除文档时同步清理原文文件。"""
    created = _create_doc_with_pdf(client, "清理原文库")
    doc_id = created["doc"]["id"]
    assert client.get(f"/api/kb/documents/{doc_id}/file").status_code == 200

    resp = client.delete(f"/api/kb/documents/{doc_id}")
    assert resp.status_code == 200, resp.text
    assert client.get(f"/api/kb/documents/{doc_id}/file").status_code == 404
    assert client.get(f"/api/kb/documents/{doc_id}/preview").status_code == 404


def test_merge_kb_sources_keeps_doc_id():
    """kb_search 命中带 doc_id 时聚合进 kb_sources，供前端原格式预览。"""
    from app.core.run_manager import _merge_kb_sources

    raw = [
        {
            "content": "【知识库：[自有] 运维知识库1｜文档：K8s 运维手册 (1)】\n控制面组件。",
            "score": 0.92,
            "source": "K8s 运维手册 (1)",
            "dataset": "[自有] 运维知识库1",
            "citation": "知识库：[自有] 运维知识库1｜文档：K8s 运维手册 (1)",
            "doc_id": "abc123",
        }
    ]
    collected: list[dict] = []
    _merge_kb_sources(collected, json.dumps(raw, ensure_ascii=False))
    assert collected[0]["doc_id"] == "abc123"
    assert collected[0]["chunks"][0]["content"].startswith("控制面组件")

    # 同一文档再次命中：doc_id 补齐到已有条目
    raw[0]["doc_id"] = ""
    raw.append({**raw[0], "doc_id": "abc123"})
    _merge_kb_sources(collected, json.dumps(raw, ensure_ascii=False))
    assert len(collected) == 1
    assert collected[0]["doc_id"] == "abc123"


def test_reparse_document_rebuilds_chunks_and_vectors(client):
    """重建知识：立即返回「解析中」，后台重建切片与向量后转「可检索」。"""
    created = _create_doc_with_pdf(client, "重建知识库")
    kb_id, doc_id = created["kb"]["id"], created["doc"]["id"]

    resp = client.post(
        f"/api/kb/documents/{doc_id}/reparse",
        json={"chunk_size": 120, "chunk_overlap": 10, "chunk_strategy": "fixed"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    # 接口只做校验并置「解析中」，解析在后台完成
    assert body["status"] == "parsing"

    # TestClient 会在请求返回前跑完后台任务：状态应已转为可检索
    listing = client.get(f"/api/kb/{kb_id}/documents").json()["documents"]
    final = next(d for d in listing if d["id"] == doc_id)
    assert final["status"] == "ready"
    assert final["chunk_size"] == 120
    assert final["chunk_overlap"] == 10
    assert final["chunk_strategy"] == "fixed"
    assert final["chunk_count"] >= 1
    assert final["has_file"] is True

    chunks = client.get(f"/api/kb/documents/{doc_id}/chunks").json()["chunks"]
    assert len(chunks) == final["chunk_count"]
    assert all(len(c["content"]) <= 160 for c in chunks)  # 120 字 + 少量重叠余量

    # 重建后检索仍能命中（未配置嵌入模型走关键词检索）
    search = client.post(
        "/api/kb/search", json={"question": "Ceph RBD", "kb_ids": [kb_id], "top_k": 4}
    ).json()
    assert any("Ceph RBD" in h["content"] for h in search["hits"])


def test_reparse_prefills_last_settings_when_body_empty(client):
    """重建请求留空配置时：沿用文档上次入库的解析设置。"""
    created = _create_doc_with_pdf(client, "重建默认配置库")
    kb_id, doc_id = created["kb"]["id"], created["doc"]["id"]

    resp = client.post(f"/api/kb/documents/{doc_id}/reparse", json={})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "parsing"

    final = client.get(f"/api/kb/{kb_id}/documents").json()["documents"][0]
    assert final["chunk_size"] == created["doc"]["chunk_size"]
    assert final["parser_engine"] == created["doc"]["parser_engine"]


def test_reparse_rejects_legacy_document_without_file(client):
    """历史入库文档没有原文：重建返回 400，列表 has_file 标记为 False。"""
    kb = _create_kb(client, "重建无原文库")
    doc = _upload(client, kb["id"], "legacy.md", "# 旧文档\n历史入库内容", "text/markdown")

    from pathlib import Path

    stored = Path(settings.kb_files_dir) / f"{doc['id']}.md"
    stored.unlink()

    listing = client.get(f"/api/kb/{kb['id']}/documents").json()["documents"]
    assert listing[0]["has_file"] is False

    resp = client.post(f"/api/kb/documents/{doc['id']}/reparse", json={})
    assert resp.status_code == 400
    assert "未保留原始文件" in resp.json()["detail"]
