"""Office 文档工具：agent 可以在会话工作区内生成 Word / Excel / PPT 文件。

- 文件落在会话工作区（与 fs__ 工具同一根目录），用户可在前端直接下载；
- docx 输入采用简化 Markdown 约定（# 标题 / - 列表 / | 表格 | / 普通段落）；
- xlsx 输入采用 JSON 结构（sheets: [{name, headers, rows}]）；
- pptx 输入采用 JSON 结构（slides: [{title, bullets}]）；
- 修改操作基于已有文件：Word 支持追加内容与文本替换，Excel 支持追加行、写单元格、新增 sheet。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .workspace_tools import download_hint, format_size, resolve_member, workspace_display

_MAX_CELLS = 20_000  # 单次写入的单元格总数上限，防止模型输出失控
_MAX_PARAS = 2_000  # Word 单次段落数上限
_MAX_SLIDES = 30    # PPT 单次生成的页数上限（防止模型输出失控）

OFFICE_TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "office__create_word",
            "description": (
                "在会话工作区生成 Word 文档（.docx）。content 使用简化 Markdown：\n"
                "# 一级标题 / ## 二级标题 / ### 三级标题；- 无序列表；1. 有序列表；"
                "| 表头 | 表头 | 下一行 | --- | --- | 之后为表格数据行；其余为正文段落；空行分段。"
                "用户要求「生成 Word / 报告 / 文档 / docx」时必须调用本工具真实生成文件，"
                "成功后必须在最终回复中给出返回的下载链接。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对工作区的保存路径，如 reports/月报.docx"},
                    "title": {"type": "string", "description": "文档标题（作为文档首行大标题，可选）"},
                    "content": {"type": "string", "description": "简化 Markdown 正文内容"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "office__modify_word",
            "description": (
                "修改会话工作区中已有的 Word 文档：append 追加简化 Markdown 内容到文末；"
                "replace 把文档中出现的旧文本替换为新文本（全部匹配）。"
                "两个操作可同时提供，先替换后追加。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "已有 .docx 的相对路径"},
                    "append": {"type": "string", "description": "追加到文末的简化 Markdown 内容（可选）"},
                    "find": {"type": "string", "description": "要替换的旧文本（可选，需与 replace_with 成对）"},
                    "replace_with": {"type": "string", "description": "替换为的新文本（可选）"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "office__create_excel",
            "description": (
                "在会话工作区生成 Excel 工作簿（.xlsx）。data 为 JSON 字符串："
                '{"sheets":[{"name":"Sheet1","headers":["列1","列2"],"rows":[["a",1],["b",2]]}]}。'
                "rows 单元格支持字符串 / 数字 / 布尔。用户要求「生成 Excel / 表格 / xlsx」时必须调用本工具，"
                "成功后必须在最终回复中给出返回的下载链接。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对工作区的保存路径，如 reports/数据.xlsx"},
                    "data": {"type": "string", "description": "JSON 字符串：{sheets:[{name,headers,rows}]}"},
                },
                "required": ["path", "data"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "office__modify_excel",
            "description": (
                "修改会话工作区中已有的 Excel 工作簿，支持多个操作一次提交。data 为 JSON 字符串："
                '{"append":[{"sheet":"Sheet1","rows":[["x",1]]}],'
                '"set":[{"sheet":"Sheet1","cell":"B2","value":"新值"}],'
                '"add_sheet":[{"name":"新表","headers":["列"],"rows":[]}]}。'
                "三类操作均可省略，按 add_sheet → append → set 顺序执行。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "已有 .xlsx 的相对路径"},
                    "data": {"type": "string", "description": "JSON 字符串：{append?,set?,add_sheet?}"},
                },
                "required": ["path", "data"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "office__create_ppt",
            "description": (
                "在会话工作区生成 PowerPoint 演示文稿（.pptx）。slides 为 JSON 字符串："
                '{"title":"封面大标题","subtitle":"副标题/日期（可选）","slides":['
                '{"title":"幻灯片标题","bullets":["要点 1","要点 2"]},'
                '{"title":"第二页标题","bullets":["要点 A","要点 B"]}'
                "]}。\n"
                "规则：slides 至少 1 页，每页 title 必填；bullets 为字符串数组（3-6 个为佳），"
                "也可省略。每页会自动套用标题+列表布局。"
                "用户要求「生成 PPT / 演示文稿 / 幻灯片 / slides / pptx」时必须调用本工具真实落盘，"
                "禁止用 HTML 页面或 Markdown 文件替代演示文稿；"
                "成功后必须在最终回复中给出返回的下载链接。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对工作区的保存路径，如 reports/产品介绍.pptx"},
                    "title": {"type": "string", "description": "封面页大标题（可选，不填则使用第一页标题作为封面）"},
                    "subtitle": {"type": "string", "description": "封面页副标题或日期（可选）"},
                    "slides": {"type": "string", "description": 'JSON 字符串：{"slides":[{"title":"...","bullets":["..."]}]...}'},
                },
                "required": ["path", "slides"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "office__read_document",
            "description": (
                "读取工作区内 .docx / .xlsx / .pptx 的内容并转成纯文本（Word 输出段落与表格行，"
                "Excel 输出各 sheet 的行列数据，PPT 输出每页标题与要点，超长截断），用于修改前查看现状。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对工作区的 .docx / .xlsx / .pptx 路径"},
                },
                "required": ["path"],
            },
        },
    },
]

_OFFICE_EXTS = {".docx", ".xlsx", ".pptx"}


def _check_ext(target: Path, allowed: set[str]) -> None:
    if target.suffix.lower() not in allowed:
        raise ValueError(f"仅支持 {'/'.join(sorted(allowed))} 文件，收到：{target.name}")


# ---------- Word ----------

_HEADING_RE = re.compile(r"^(#{1,4})\s+(.*)$")
_UL_RE = re.compile(r"^[-*]\s+(.*)$")
_OL_RE = re.compile(r"^(\d+)[.、)]\s+(.*)$")
_TABLE_ROW_RE = re.compile(r"^\s*\|(.+)\|\s*$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")

# 行内 Markdown：**加粗** / __加粗__ / `代码` / [文本](链接) / *斜体*
_INLINE_RE = re.compile(r"\*\*(.+?)\*\*|__(.+?)__|`([^`]+)`|\[([^\]]+)\]\(([^)]*)\)|\*([^*\n]+)\*")


def _add_inline_runs(paragraph: Any, text: str) -> None:
    """把行内 Markdown 转成带格式的 run，避免 ** / ` 等标记原样落入文档正文。"""
    pos = 0
    for match in _INLINE_RE.finditer(text):
        if match.start() > pos:
            paragraph.add_run(text[pos : match.start()])
        bold, bold2, code, link_text, _link_url, italic = match.groups()
        if bold is not None or bold2 is not None:
            run = paragraph.add_run(bold if bold is not None else bold2)
            run.bold = True
        elif code is not None:
            run = paragraph.add_run(code)
            run.font.name = "Consolas"
        elif link_text is not None:
            paragraph.add_run(link_text)
        else:
            run = paragraph.add_run(italic or "")
            run.italic = True
        pos = match.end()
    if pos < len(text):
        paragraph.add_run(text[pos:])


def _split_table_row(line: str) -> list[str]:
    body = line.strip().strip("|")
    return [cell.strip() for cell in body.split("|")]


def _write_markdown_into_doc(doc: Any, content: str, stats: dict[str, int]) -> None:
    """把简化 Markdown 逐行写入 docx Document，累计统计到 stats。"""
    lines = (content or "").split("\n")
    i = 0
    while i < len(lines):
        if stats["items"] >= _MAX_PARAS:
            raise ValueError(f"内容过长：段落/表格行总数超过 {_MAX_PARAS} 上限")
        line = lines[i].rstrip()
        if not line.strip():
            i += 1
            continue

        heading = _HEADING_RE.match(line)
        if heading:
            level = min(len(heading.group(1)), 4)
            para = doc.add_heading("", level=level)
            _add_inline_runs(para, heading.group(2).strip())
            stats["items"] += 1
            i += 1
            continue

        # 表格：当前行是表格行，且下一行是分隔行（或已是连续表格行）
        if _TABLE_ROW_RE.match(line):
            block: list[list[str]] = []
            while i < len(lines):
                row_line = lines[i].rstrip()
                if not _TABLE_ROW_RE.match(row_line):
                    break
                if not _TABLE_SEP_RE.match(row_line):
                    block.append(_split_table_row(row_line))
                i += 1
            if block:
                cols = max(len(r) for r in block)
                table = doc.add_table(rows=len(block), cols=cols)
                table.style = "Table Grid"
                for r, row in enumerate(block):
                    for c in range(cols):
                        cell = table.cell(r, c)
                        _add_inline_runs(cell.paragraphs[0], row[c] if c < len(row) else "")
                _style_table_header(table, cols)
                stats["items"] += len(block)
            continue

        ul = _UL_RE.match(line)
        if ul:
            _add_inline_runs(doc.add_paragraph(style="List Bullet"), ul.group(1).strip())
            stats["items"] += 1
            i += 1
            continue

        ol = _OL_RE.match(line)
        if ol:
            _add_inline_runs(doc.add_paragraph(style="List Number"), ol.group(2).strip())
            stats["items"] += 1
            i += 1
            continue

        _add_inline_runs(doc.add_paragraph(), line)
        stats["items"] += 1
        i += 1


def _style_table_header(table: Any, cols: int) -> None:
    """表头加粗 + 浅紫底纹，让 Word 表格看起来更有层次。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    for c in range(cols):
        cell = table.cell(0, c)
        for run in cell.paragraphs[0].runs:
            run.bold = True
        tc_pr = cell._tc.get_or_add_tcPr()
        shade = OxmlElement("w:shd")
        shade.set(qn("w:val"), "clear")
        shade.set(qn("w:color"), "auto")
        shade.set(qn("w:fill"), "EEF2FF")
        tc_pr.append(shade)


def _create_word(session_id: str, args: dict[str, Any], workspace_dir: str | None) -> str:
    import docx  # 延迟导入：未安装时仅本工具报错

    rel = str(args.get("path") or "").strip()
    if not rel:
        raise ValueError("path 不能为空")
    suffix = Path(rel).suffix.lower()
    if suffix and suffix != ".docx":
        raise ValueError(f"仅支持 .docx 文件，收到：{suffix}")
    if not suffix:
        rel += ".docx"
    _root, target = resolve_member(session_id, rel, workspace_dir)
    _check_ext(target, {".docx"})

    doc = docx.Document()
    title = str(args.get("title") or "").strip()
    if title:
        _add_inline_runs(doc.add_heading("", level=0), title)
    stats = {"items": 0}
    _write_markdown_into_doc(doc, str(args.get("content") or ""), stats)
    if stats["items"] == 0 and not title:
        raise ValueError("content 为空，未生成任何内容")

    target.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(target))
    size = target.stat().st_size
    return (
        f"已生成 Word 文档：{target.name}（{stats['items']} 个段落/表格行）"
        + download_hint(session_id, rel, size)
    )


def _modify_word(session_id: str, args: dict[str, Any], workspace_dir: str | None) -> str:
    import docx

    rel = str(args.get("path") or "").strip()
    _root, target = resolve_member(session_id, rel, workspace_dir)
    _check_ext(target, {".docx"})
    if not target.is_file():
        raise FileNotFoundError(f"文档不存在：{rel}（可先用 office__create_word 生成）")

    doc = docx.Document(str(target))
    actions: list[str] = []

    find = str(args.get("find") or "")
    if find:
        replace_with = str(args.get("replace_with") or "")
        hits = 0
        for para in doc.paragraphs:
            for run in para.runs:
                if find in run.text:
                    run.text = run.text.replace(find, replace_with)
                    hits += 1
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    for para in cell.paragraphs:
                        for run in para.runs:
                            if find in run.text:
                                run.text = run.text.replace(find, replace_with)
                                hits += 1
        actions.append(f"替换 {hits} 处「{find[:20]}」" if hits else f"未找到「{find[:20]}」（未替换）")

    append = str(args.get("append") or "")
    if append.strip():
        stats = {"items": 0}
        _write_markdown_into_doc(doc, append, stats)
        actions.append(f"追加 {stats['items']} 个段落/表格行")

    if not actions:
        raise ValueError("未提供任何修改操作（find/replace_with 或 append）")
    doc.save(str(target))
    size = target.stat().st_size
    return f"已修改 Word 文档：{target.name}（{'；'.join(actions)}）" + download_hint(session_id, rel, size)


# ---------- Excel ----------

def _parse_json_arg(raw: Any, name: str) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    text = str(raw or "").strip()
    # 容错：模型有时包 ```json 围栏
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{name} 不是合法 JSON：{exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{name} 必须是 JSON 对象")
    return data


def _norm_cell(value: Any) -> Any:
    if isinstance(value, str):
        # 模型偶尔把 Markdown 强调标记写进单元格，入库前清理，保持纯文本表格
        text = re.sub(r"\*\*(.+?)\*\*", r"\1", value)
        text = re.sub(r"^__(.+?)__$", r"\1", text)
        return text.replace("`", "")
    if value is None or isinstance(value, (int, float, bool)):
        return value
    return str(value)


def _fill_sheet(ws: Any, headers: list[Any], rows: list[Any], stats: dict[str, int]) -> None:
    if headers:
        ws.append([_norm_cell(h) for h in headers])
        stats["cells"] += len(headers)
    for row in rows:
        if not isinstance(row, list):
            row = [row]
        if stats["cells"] + len(row) > _MAX_CELLS:
            raise ValueError(f"数据量过大：单元格总数超过 {_MAX_CELLS} 上限")
        ws.append([_norm_cell(c) for c in row])
        stats["cells"] += len(row)
        stats["rows"] += 1


def _style_sheet(ws: Any, has_header: bool) -> None:
    """表头加粗居中 + 淡紫底纹 + 细边框 + 冻结首行 + 自适应列宽。"""
    try:
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter

        thin = Side(style="thin", color="DCE3F0")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)
        header_fill = PatternFill("solid", fgColor="EEF2FF")
        header_font = Font(bold=True, color="1E293B")
        header_align = Alignment(horizontal="center", vertical="center")

        for row in ws.iter_rows():
            for cell in row:
                cell.border = border
                if has_header and cell.row == 1:
                    cell.font = header_font
                    cell.fill = header_fill
                    cell.alignment = header_align
        if has_header:
            ws.freeze_panes = "A2"
        for col in ws.columns:
            width = max((len(str(cell.value)) for cell in col if cell.value is not None), default=6)
            ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(width + 4, 10), 36)
    except Exception:  # 样式失败不影响数据写入
        pass


def _create_excel(session_id: str, args: dict[str, Any], workspace_dir: str | None) -> str:
    from openpyxl import Workbook

    rel = str(args.get("path") or "").strip()
    if not rel:
        raise ValueError("path 不能为空")
    suffix = Path(rel).suffix.lower()
    if suffix and suffix != ".xlsx":
        raise ValueError(f"仅支持 .xlsx 文件，收到：{suffix}")
    if not suffix:
        rel += ".xlsx"
    _root, target = resolve_member(session_id, rel, workspace_dir)
    _check_ext(target, {".xlsx"})

    data = _parse_json_arg(args.get("data"), "data")
    sheets = data.get("sheets")
    if not isinstance(sheets, list) or not sheets:
        raise ValueError('data 缺少 sheets，如 {"sheets":[{"name":"Sheet1","headers":[],"rows":[]}]}')

    wb = Workbook()
    wb.remove(wb.active)
    stats = {"cells": 0, "rows": 0}
    used_names: set[str] = set()
    for index, sheet in enumerate(sheets[:20]):
        if not isinstance(sheet, dict):
            continue
        name = str(sheet.get("name") or f"Sheet{index + 1}")[:31]
        while name in used_names:
            name = f"{name[:28]}_"
        used_names.add(name)
        ws = wb.create_sheet(title=name)
        headers = sheet.get("headers") or []
        rows = sheet.get("rows") or []
        if not isinstance(headers, list) or not isinstance(rows, list):
            raise ValueError(f"sheet {name} 的 headers/rows 必须是数组")
        _fill_sheet(ws, headers, rows, stats)
        _style_sheet(ws, bool(headers))

    if not wb.sheetnames:
        raise ValueError("未创建任何 sheet")
    target.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(target))
    size = target.stat().st_size
    return (
        f"已生成 Excel 工作簿：{target.name}（{len(wb.sheetnames)} 个 sheet，"
        f"{stats['rows']} 行数据）" + download_hint(session_id, rel, size)
    )


def _modify_excel(session_id: str, args: dict[str, Any], workspace_dir: str | None) -> str:
    from openpyxl import load_workbook

    rel = str(args.get("path") or "").strip()
    _root, target = resolve_member(session_id, rel, workspace_dir)
    _check_ext(target, {".xlsx"})
    if not target.is_file():
        raise FileNotFoundError(f"工作簿不存在：{rel}（可先用 office__create_excel 生成）")

    data = _parse_json_arg(args.get("data"), "data")
    wb = load_workbook(str(target))
    stats = {"cells": 0, "rows": 0}
    actions: list[str] = []

    def get_sheet(name: Any) -> Any:
        sheet_name = str(name or "").strip()
        if not sheet_name:
            sheet_name = wb.sheetnames[0]
        if sheet_name not in wb.sheetnames:
            raise ValueError(f"sheet 不存在：{sheet_name}（现有：{'、'.join(wb.sheetnames)}）")
        return wb[sheet_name]

    for item in data.get("add_sheet") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or f"Sheet{len(wb.sheetnames) + 1}")[:31]
        if name in wb.sheetnames:
            raise ValueError(f"sheet 已存在：{name}")
        ws = wb.create_sheet(title=name)
        headers = item.get("headers") or []
        rows = item.get("rows") or []
        _fill_sheet(ws, headers, rows, stats)
        _style_sheet(ws, bool(headers))
        actions.append(f"新增 sheet「{name}」（{len(rows)} 行）")

    for item in data.get("append") or []:
        if not isinstance(item, dict):
            continue
        ws = get_sheet(item.get("sheet"))
        rows = item.get("rows") or []
        if not isinstance(rows, list):
            raise ValueError("append.rows 必须是数组")
        before = stats["rows"]
        _fill_sheet(ws, [], rows, stats)
        actions.append(f"向「{ws.title}」追加 {stats['rows'] - before} 行")

    for item in data.get("set") or []:
        if not isinstance(item, dict):
            continue
        ws = get_sheet(item.get("sheet"))
        cell = str(item.get("cell") or "").strip().upper()
        if not re.fullmatch(r"[A-Z]{1,3}[0-9]{1,7}", cell):
            raise ValueError(f"非法单元格坐标：{cell or '(空)'}（示例 B2）")
        ws[cell] = _norm_cell(item.get("value"))
        stats["cells"] += 1
        actions.append(f"写入 {ws.title}!{cell}")

    if not actions:
        raise ValueError("未提供任何修改操作（append / set / add_sheet）")
    wb.save(str(target))
    size = target.stat().st_size
    return f"已修改 Excel：{target.name}（{'；'.join(actions)}）" + download_hint(session_id, rel, size)


# ---------- PPT ----------

def _parse_ppt_slides(raw: Any) -> list[dict[str, Any]]:
    """解析 PPT slides 参数，容错 JSON 字符串 / 带 ```json 围栏 / 已有 dict。"""
    if isinstance(raw, list):
        slides = raw
    elif isinstance(raw, dict):
        slides = raw.get("slides") or raw.get("pages") or []
    else:
        text = str(raw or "").strip()
        fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
        if fence:
            text = fence.group(1).strip()
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"slides 不是合法 JSON：{exc}") from exc
        if isinstance(data, list):
            slides = data
        elif isinstance(data, dict):
            slides = data.get("slides") or data.get("pages") or []
        else:
            raise ValueError("slides 必须是数组或 {slides: [...]} 对象")
    if not isinstance(slides, list) or not slides:
        raise ValueError("slides 至少需要 1 页")
    if len(slides) > _MAX_SLIDES:
        raise ValueError(f"页数过多：{len(slides)} 超过上限 {_MAX_SLIDES}")
    validated: list[dict[str, Any]] = []
    for i, slide in enumerate(slides):
        if not isinstance(slide, dict):
            raise ValueError(f"第 {i + 1} 页格式错误：需要 {{title, bullets}} 对象")
        title = str(slide.get("title") or slide.get("heading") or "").strip()
        if not title:
            raise ValueError(f"第 {i + 1} 页缺少 title")
        bullets_raw = slide.get("bullets") or slide.get("points") or slide.get("content") or []
        if isinstance(bullets_raw, str):
            bullets = [b.strip() for b in re.split(r"[;；\n]", bullets_raw) if b.strip()]
        elif isinstance(bullets_raw, list):
            bullets = [str(b).strip() for b in bullets_raw if str(b).strip()]
        else:
            bullets = []
        validated.append({"title": title, "bullets": bullets[:8]})
    return validated


def _create_ppt(session_id: str, args: dict[str, Any], workspace_dir: str | None) -> str:
    import pptx  # 延迟导入：未安装时仅本工具报错
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import PP_PLACEHOLDER

    rel = str(args.get("path") or "").strip()
    if not rel:
        raise ValueError("path 不能为空")
    suffix = Path(rel).suffix.lower()
    if suffix and suffix != ".pptx":
        raise ValueError(f"仅支持 .pptx 文件，收到：{suffix}")
    if not suffix:
        rel += ".pptx"
    _root, target = resolve_member(session_id, rel, workspace_dir)
    _check_ext(target, {".pptx"})

    slides_data = _parse_ppt_slides(args.get("slides"))
    cover_title = str(args.get("title") or "").strip()
    cover_subtitle = str(args.get("subtitle") or "").strip() or None

    prs = pptx.Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    # --- 封面页（标题幻灯片布局 index=0）---
    if cover_title:
        layout = prs.slide_layouts[0]
        slide = prs.slides.add_slide(layout)
        if slide.shapes.title:
            slide.shapes.title.text = cover_title
            for run in slide.shapes.title.text_frame.paragraphs[0].runs:
                run.font.size = Pt(44)
                run.font.bold = True
                run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)
        if len(slide.placeholders) > 1 and cover_subtitle:
            ph = slide.placeholders[1]
            if ph.has_text_frame:
                ph.text_frame.text = cover_subtitle
                for run in ph.text_frame.paragraphs[0].runs:
                    run.font.size = Pt(20)
                    run.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)
    else:
        # 无封面 title 时用第一页内容做封面，第一页正文从后续内容开始
        first = slides_data[0]
        layout = prs.slide_layouts[0]
        slide = prs.slides.add_slide(layout)
        if slide.shapes.title:
            slide.shapes.title.text = first["title"]
            for run in slide.shapes.title.text_frame.paragraphs[0].runs:
                run.font.size = Pt(44)
                run.font.bold = True
                run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)
        slides_data = slides_data[1:]

    # --- 内容页（标题和内容布局 index=1）---
    for slide_data in slides_data:
        layout = prs.slide_layouts[1]
        slide = prs.slides.add_slide(layout)
        # 标题
        if slide.shapes.title:
            slide.shapes.title.text = slide_data["title"]
            for run in slide.shapes.title.text_frame.paragraphs[0].runs:
                run.font.size = Pt(32)
                run.font.bold = True
                run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)
        # 正文（bullets）
        body_ph = None
        for ph in slide.placeholders:
            if ph.placeholder_format.type in (
                PP_PLACEHOLDER.BODY,
                PP_PLACEHOLDER.OBJECT,
            ):
                body_ph = ph
                break
        if body_ph is not None and slide_data["bullets"]:
            tf = body_ph.text_frame
            tf.clear()
            for idx, bullet in enumerate(slide_data["bullets"]):
                p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
                p.level = 0
                p.text = bullet
                p.font.size = Pt(24)
                p.font.color.rgb = RGBColor(0x33, 0x41, 0x55)

    # --- 结尾页 ---
    layout = prs.slide_layouts[0]
    slide = prs.slides.add_slide(layout)
    if slide.shapes.title:
        slide.shapes.title.text = "谢谢观看"
        for run in slide.shapes.title.text_frame.paragraphs[0].runs:
            run.font.size = Pt(40)
            run.font.bold = True
            run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

    target.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(target))
    size = target.stat().st_size
    return (
        f"已生成 PPT 演示文稿：{target.name}（共 {len(prs.slides)} 页）"
        + download_hint(session_id, rel, size)
    )


# ---------- 读取 ----------

def _read_document(session_id: str, args: dict[str, Any], workspace_dir: str | None) -> str:
    rel = str(args.get("path") or "").strip()
    _root, target = resolve_member(session_id, rel, workspace_dir)
    _check_ext(target, _OFFICE_EXTS)
    if not target.is_file():
        raise FileNotFoundError(f"文件不存在：{rel}")

    if target.suffix.lower() == ".docx":
        import docx

        doc = docx.Document(str(target))
        lines: list[str] = []
        for para in doc.paragraphs:
            text = para.text.strip()
            if text:
                lines.append(text)
            if len(lines) >= 300:
                break
        for table in doc.tables[:5]:
            for row in table.rows[:50]:
                lines.append("| " + " | ".join(cell.text.strip() for cell in row.cells) + " |")
        body = "\n".join(lines) or "（空文档）"
        return f"Word 文档：{target.name}（{format_size(target.stat().st_size)}）\n---\n{body}"

    if target.suffix.lower() == ".pptx":
        import pptx

        prs = pptx.Presentation(str(target))
        parts: list[str] = []
        for i, slide in enumerate(prs.slides, start=1):
            lines: list[str] = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    text = shape.text_frame.text.strip()
                    if text:
                        lines.append(text)
            parts.append(f"### 第 {i} 页\n" + "\n".join(lines) if lines else f"### 第 {i} 页\n（无文字内容）")
            if i >= 30:
                parts.append("…（截断）")
                break
        body = "\n\n".join(parts) or "（空演示文稿）"
        return f"PPT 演示文稿：{target.name}（{len(prs.slides)} 页，{format_size(target.stat().st_size)}）\n---\n{body}"

    from openpyxl import load_workbook

    wb = load_workbook(str(target), read_only=True, data_only=True)
    parts: list[str] = []
    for name in wb.sheetnames[:10]:
        ws = wb[name]
        parts.append(f"## sheet：{name}（{ws.max_row} 行 × {ws.max_column} 列）")
        for r, row in enumerate(ws.iter_rows(max_row=60, values_only=True)):
            parts.append("| " + " | ".join("" if c is None else str(c) for c in row) + " |")
            if r >= 59:
                parts.append("…（截断）")
                break
    wb.close()
    return f"Excel：{target.name}（{format_size(target.stat().st_size)}）\n" + "\n".join(parts)


async def execute_office_tool(
    session_id: str, full_name: str, args: dict[str, Any], workspace_dir: str | None = None
) -> str:
    """执行 office__ 内置工具，返回回灌给模型的结果（含下载链接）。"""
    action = full_name.split("__", 1)[1] if "__" in full_name else full_name
    if action == "create_word":
        return _create_word(session_id, args, workspace_dir)
    if action == "modify_word":
        return _modify_word(session_id, args, workspace_dir)
    if action == "create_excel":
        return _create_excel(session_id, args, workspace_dir)
    if action == "modify_excel":
        return _modify_excel(session_id, args, workspace_dir)
    if action == "create_ppt":
        return _create_ppt(session_id, args, workspace_dir)
    if action == "read_document":
        return _read_document(session_id, args, workspace_dir)
    raise ValueError(f"未知的 Office 工具: {full_name}")


__all__ = ["OFFICE_TOOL_SPECS", "execute_office_tool", "workspace_display"]
