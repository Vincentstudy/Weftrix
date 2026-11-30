"""文档在线预览测试：docx→HTML、xlsx→表格数据、文本预览、不支持类型与异常。"""
from __future__ import annotations

import asyncio

from app.core.document_preview import build_preview
from app.core.office_tools import execute_office_tool
from app.core.workspace_tools import execute_fs_tool, resolve_member


def _preview(session: str, rel: str) -> dict:
    _root, target = resolve_member(session, rel)
    return build_preview(target)


def test_word_preview_renders_html():
    session = "unit-preview-word"
    asyncio.run(
        execute_office_tool(
            session,
            "office__create_word",
            {
                "path": "reports/巡检报告.docx",
                "title": "巡检报告",
                "content": "# 第一章 概述\n本季度运行平稳。\n\n- 指标 A 正常\n- 指标 B 正常\n\n"
                "| 项目 | 状态 | 数量 |\n| --- | --- | --- |\n| 主机 | 正常 | 12 |\n",
            },
        )
    )

    data = _preview(session, "reports/巡检报告.docx")
    assert data["kind"] == "word"
    assert data["name"] == "巡检报告.docx"
    assert "<h1>" in data["html"] and "第一章 概述" in data["html"]
    assert "<table>" in data["html"] and "<td>主机</td>" in data["html"]
    assert "<ul>" in data["html"] and "<li>指标 A 正常</li>" in data["html"]
    assert data["truncated"] is False


def test_word_preview_escapes_html():
    session = "unit-preview-escape"
    asyncio.run(
        execute_office_tool(
            session,
            "office__create_word",
            {"path": "xss.docx", "content": "正文 <script>alert(1)</script>"},
        )
    )
    data = _preview(session, "xss.docx")
    assert "<script>" not in data["html"]
    assert "&lt;script&gt;" in data["html"]


def test_excel_preview_returns_sheets():
    session = "unit-preview-excel"
    asyncio.run(
        execute_office_tool(
            session,
            "office__create_excel",
            {
                "path": "reports/数据.xlsx",
                "data": '{"sheets":[{"name":"汇总","headers":["名称","数量"],'
                '"rows":[["主机",12],["应用",3]]}]}',
            },
        )
    )

    data = _preview(session, "reports/数据.xlsx")
    assert data["kind"] == "excel"
    assert [s["name"] for s in data["sheets"]] == ["汇总"]
    sheet = data["sheets"][0]
    assert sheet["rows"][0] == ["名称", "数量"]
    assert sheet["rows"][1] == ["主机", "12"]
    assert sheet["total_rows"] == 3
    assert sheet["truncated"] is False


def test_ppt_preview_returns_slides():
    session = "unit-preview-ppt"
    asyncio.run(
        execute_office_tool(
            session,
            "office__create_ppt",
            {
                "path": "reports/海底世界.pptx",
                "title": "海底世界规范",
                "subtitle": "2026-11-12",
                "slides": (
                    '{"slides":[{"title":"范围","bullets":["适用于游客","适用于工作人员"]},'
                    '{"title":"安全","bullets":["儿童需陪同"]}]}'
                ),
            },
        )
    )

    data = _preview(session, "reports/海底世界.pptx")
    assert data["kind"] == "ppt"
    assert data["name"] == "海底世界.pptx"
    assert data["total"] == 4  # 封面 + 2 内容页 + 结尾页
    assert data["truncated"] is False
    first = data["slides"][0]
    assert first["title"] == "海底世界规范"
    assert any("2026-11-12" in line["text"] for line in first["lines"])
    second = data["slides"][1]
    assert second["title"] == "范围"
    assert [line["text"] for line in second["lines"]] == ["适用于游客", "适用于工作人员"]


def test_text_and_unsupported_preview():
    session = "unit-preview-text"
    asyncio.run(execute_fs_tool(session, "fs__write_file", {"path": "notes/a.md", "content": "# hi"}))
    asyncio.run(execute_fs_tool(session, "fs__write_file", {"path": "a.bin", "content": "x"}))

    text = _preview(session, "notes/a.md")
    assert text["kind"] == "text" and text["text"] == "# hi"

    other = _preview(session, "a.bin")
    assert other["kind"] == "unsupported"
    assert "下载" in other["message"]


def test_preview_api(client):
    resp = client.post("/api/sessions", json={"title": "preview-api"})
    assert resp.status_code == 201
    session_id = resp.json()["id"]
    asyncio.run(
        execute_office_tool(
            session_id,
            "office__create_excel",
            {
                "path": "表.xlsx",
                "data": '{"sheets":[{"name":"S1","headers":["A"],"rows":[["1"]]}]}',
            },
        )
    )

    preview = client.get(
        f"/api/workspace/sessions/{session_id}/preview", params={"path": "表.xlsx"}
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["kind"] == "excel"
    assert body["sheets"][0]["rows"] == [["A"], ["1"]]

    missing = client.get(
        f"/api/workspace/sessions/{session_id}/preview", params={"path": "nope.docx"}
    )
    assert missing.status_code == 404

    escape = client.get(
        f"/api/workspace/sessions/{session_id}/preview", params={"path": "../other/secret.docx"}
    )
    assert escape.status_code == 403


def test_pdf_preview_returns_metadata():
    session = "unit-preview-pdf"
    _root, target = resolve_member(session, "docs/运维手册.pdf")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"%PDF-1.4\n%fake pdf body\n")

    data = _preview(session, "docs/运维手册.pdf")
    assert data["kind"] == "pdf"
    assert data["name"] == "运维手册.pdf"
    assert data["size"] == target.stat().st_size


def test_pdf_preview_api(client):
    resp = client.post("/api/sessions", json={"title": "pdf-preview-api"})
    assert resp.status_code == 201
    session_id = resp.json()["id"]
    _root, target = resolve_member(session_id, "报告/巡检报告.pdf")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"%PDF-1.4\n%fake pdf body\n")

    preview = client.get(
        f"/api/workspace/sessions/{session_id}/preview", params={"path": "报告/巡检报告.pdf"}
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["kind"] == "pdf"
    assert body["name"] == "巡检报告.pdf"

    # 下载接口返回真实 PDF 字节，前端据此生成 blob 地址内嵌预览
    download = client.get(
        f"/api/workspace/sessions/{session_id}/download", params={"path": "报告/巡检报告.pdf"}
    )
    assert download.status_code == 200
    assert download.content.startswith(b"%PDF")
    assert download.headers["content-type"] == "application/pdf"
