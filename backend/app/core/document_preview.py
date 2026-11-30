"""文档在线预览：把工作区内的 Word / Excel / PPT 转成前端可直接渲染的结构。

- .docx → 受限 HTML（标题 / 段落 / 列表 / 表格），文本全部转义，前端只做展示；
- .xlsx → 各 sheet 的行列数据，前端用表格渲染；
- .pptx → 每页标题与正文段落（含层级），前端按幻灯片卡片渲染；
- 常见纯文本（md/txt/csv/json 等）→ 原文字符串；
- 其他类型返回 unsupported，由前端提示下载查看。
"""
from __future__ import annotations

import html
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

_MAX_FILE_BYTES = 30 * 1024 * 1024  # 超过 30MB 不做在线预览
_MAX_WORD_BLOCKS = 2_000
_MAX_SHEET_ROWS = 300
_MAX_SHEET_COLS = 60
_MAX_SHEETS = 20
_MAX_TEXT_CHARS = 200_000
_MAX_SLIDES = 60
_MAX_SLIDE_LINES = 40

_TEXT_EXTS = {
    ".md",
    ".markdown",
    ".txt",
    ".log",
    ".csv",
    ".tsv",
    ".json",
    ".yaml",
    ".yml",
    ".xml",
    ".html",
    ".py",
    ".js",
    ".ts",
    ".sh",
}


def _escape(text: str) -> str:
    return html.escape(text).replace("\n", "<br>")


def _run_html(run: Any) -> str:
    text = run.text
    if not text:
        return ""
    piece = _escape(text)
    if run.bold:
        piece = f"<strong>{piece}</strong>"
    if run.italic:
        piece = f"<em>{piece}</em>"
    return piece


def _para_inner(para: Any) -> str:
    inner = "".join(_run_html(run) for run in para.runs)
    return inner or _escape(para.text)


def _docx_to_html(target: Path) -> dict[str, Any]:
    import docx
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = docx.Document(str(target))
    blocks: list[tuple[str, Any]] = []
    truncated = False

    for child in doc.element.body.iterchildren():
        if len(blocks) >= _MAX_WORD_BLOCKS:
            truncated = True
            break
        if child.tag == qn("w:p"):
            para = Paragraph(child, doc)
            text = para.text.strip()
            if not text:
                continue
            style = ((para.style.name if para.style is not None else "") or "").lower()
            level = 0
            if style.startswith("heading"):
                digits = "".join(ch for ch in style if ch.isdigit())
                level = min(int(digits), 4) if digits else 1
            elif style == "title":
                level = 1
            if level:
                blocks.append(("heading", (level, _para_inner(para))))
            elif "list bullet" in style:
                blocks.append(("ul", _para_inner(para)))
            elif "list number" in style:
                blocks.append(("ol", _para_inner(para)))
            else:
                blocks.append(("p", _para_inner(para)))
        elif child.tag == qn("w:tbl"):
            table = Table(child, doc)
            rows: list[str] = []
            for row in table.rows:
                cells = "".join(f"<td>{_escape(cell.text.strip())}</td>" for cell in row.cells)
                rows.append(f"<tr>{cells}</tr>")
            if rows:
                blocks.append(("table", "".join(rows)))

    parts: list[str] = []
    open_list: str | None = None

    def close_list() -> None:
        nonlocal open_list
        if open_list:
            parts.append(f"</{open_list}>")
            open_list = None

    for kind, payload in blocks:
        if kind in ("ul", "ol"):
            if open_list != kind:
                close_list()
                parts.append(f"<{kind}>")
                open_list = kind
            parts.append(f"<li>{payload}</li>")
            continue
        close_list()
        if kind == "heading":
            level, inner = payload
            parts.append(f"<h{level}>{inner}</h{level}>")
        elif kind == "p":
            parts.append(f"<p>{payload}</p>")
        elif kind == "table":
            parts.append(f"<table>{payload}</table>")
    close_list()

    return {
        "kind": "word",
        "name": target.name,
        "size": target.stat().st_size,
        "html": "".join(parts),
        "truncated": truncated,
    }


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, (date, time)):
        return value.isoformat()
    return str(value)


def _xlsx_to_sheets(target: Path) -> dict[str, Any]:
    from openpyxl import load_workbook

    wb = load_workbook(str(target), read_only=True, data_only=True)
    sheets: list[dict[str, Any]] = []
    truncated = False
    try:
        for name in wb.sheetnames[:_MAX_SHEETS]:
            ws = wb[name]
            total_rows = ws.max_row or 0
            total_cols = ws.max_column or 0
            rows: list[list[str]] = []
            for row in ws.iter_rows(
                max_row=min(total_rows, _MAX_SHEET_ROWS),
                max_col=min(total_cols, _MAX_SHEET_COLS),
                values_only=True,
            ):
                cells = [_cell_text(value) for value in row]
                while cells and cells[-1] == "":
                    cells.pop()
                rows.append(cells)
            while rows and not any(rows[-1]):
                rows.pop()
            if total_rows > _MAX_SHEET_ROWS or total_cols > _MAX_SHEET_COLS:
                truncated = True
            sheets.append(
                {
                    "name": name,
                    "rows": rows,
                    "total_rows": total_rows,
                    "total_cols": total_cols,
                    "truncated": total_rows > _MAX_SHEET_ROWS or total_cols > _MAX_SHEET_COLS,
                }
            )
    finally:
        wb.close()

    return {
        "kind": "excel",
        "name": target.name,
        "size": target.stat().st_size,
        "sheets": sheets,
        "truncated": truncated,
    }


def _text_preview(target: Path) -> dict[str, Any]:
    raw = target.read_bytes()[:_MAX_TEXT_CHARS * 4]
    text = raw.decode("utf-8", errors="replace")
    truncated = target.stat().st_size > len(raw) or len(text) > _MAX_TEXT_CHARS
    return {
        "kind": "text",
        "name": target.name,
        "size": target.stat().st_size,
        "text": text[:_MAX_TEXT_CHARS],
        "truncated": truncated,
    }


def _shape_lines(shape: Any) -> list[dict[str, Any]]:
    """抽取形状内的段落文本与层级；表格按行拼接为一行文本。"""
    if getattr(shape, "has_table", False) and shape.has_table:
        rows: list[dict[str, Any]] = []
        for row in shape.table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            line = " | ".join(cells).strip(" |")
            if line:
                rows.append({"level": 0, "text": line})
        return rows
    if not getattr(shape, "has_text_frame", False):
        return []
    lines: list[dict[str, Any]] = []
    for para in shape.text_frame.paragraphs:
        text = "".join(run.text for run in para.runs).strip() or para.text.strip()
        if text:
            lines.append({"level": min(int(para.level or 0), 4), "text": text})
    return lines


def _pptx_to_slides(target: Path) -> dict[str, Any]:
    import pptx

    prs = pptx.Presentation(str(target))
    slides: list[dict[str, Any]] = []
    truncated = False
    for index, slide in enumerate(prs.slides, start=1):
        if index > _MAX_SLIDES:
            truncated = True
            break
        title_shape = slide.shapes.title
        title = ""
        if title_shape is not None and getattr(title_shape, "has_text_frame", False):
            title = title_shape.text_frame.text.strip()

        lines: list[dict[str, Any]] = []
        title_id = title_shape.shape_id if title_shape is not None else None
        for shape in slide.shapes:
            # shapes.title 每次返回新的代理对象，按 shape_id 排除标题占位符
            if title_id is not None and shape.shape_id == title_id:
                continue
            lines.extend(_shape_lines(shape))
            if len(lines) >= _MAX_SLIDE_LINES:
                lines = lines[:_MAX_SLIDE_LINES]
                truncated = True
                break

        slides.append({"index": index, "title": title, "lines": lines})

    return {
        "kind": "ppt",
        "name": target.name,
        "size": target.stat().st_size,
        "slides": slides,
        "total": len(prs.slides),
        "truncated": truncated,
    }


def build_preview(target: Path) -> dict[str, Any]:
    """根据文件后缀生成预览数据；不支持的格式返回 kind=unsupported。"""
    if not target.is_file():
        raise FileNotFoundError(f"文件不存在：{target.name}")
    if target.stat().st_size > _MAX_FILE_BYTES:
        raise ValueError("文件超过 30MB，请下载后查看")

    suffix = target.suffix.lower()
    if suffix == ".docx":
        return _docx_to_html(target)
    if suffix == ".pptx":
        return _pptx_to_slides(target)
    if suffix in {".xlsx", ".xlsm"}:
        return _xlsx_to_sheets(target)
    if suffix == ".pdf":
        # PDF 由前端带认证头拉取二进制后内嵌浏览器阅读器，这里只需返回元信息
        return {"kind": "pdf", "name": target.name, "size": target.stat().st_size}
    if suffix in _TEXT_EXTS:
        return _text_preview(target)
    return {
        "kind": "unsupported",
        "name": target.name,
        "size": target.stat().st_size,
        "message": f"暂不支持 {suffix or '该'} 格式在线预览，请下载后查看",
    }


__all__ = ["build_preview"]
