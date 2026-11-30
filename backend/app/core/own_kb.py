"""平台自有知识库：文档解析、切片、向量化与混合检索。

知识库分两类（参考 WeKnora 的知识库类型）：
- document：文档类型，上传文档后切片入库
- qa：问答类型，维护「问题-答案」对

配置了嵌入模型时，切片/问答对写入 Weaviate（由平台计算向量，类 vectorizer=none）；
向量库或嵌入模型不可用时自动退回关键词检索，保证检索始终可用。
"""
from __future__ import annotations

import hashlib
import html
import io
import json
import logging
import math
import re
import zipfile
from collections import Counter
from typing import Any

from . import embedding, weaviate_store

log = logging.getLogger(__name__)

# 知识库类型元数据：接口直接下发给前端渲染
KB_TYPES: list[dict[str, str]] = [
    {
        "value": "document",
        "label": "文档类型",
        "description": "上传制度、手册、工单等文档，自动切片并建立向量索引",
    },
    {
        "value": "qa",
        "label": "问答类型",
        "description": "维护问题与标准答案，命中后直接返回答案，适合 FAQ/话术",
    },
]
KB_TYPE_LABELS = {item["value"]: item["label"] for item in KB_TYPES}
# 向量命中最低余弦相似度，过低视为不相关
MIN_VECTOR_SCORE = 0.2

# 可直接按 UTF-8 文本解析的格式
_TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".csv",
    ".tsv",
    ".log",
    ".json",
    ".yaml",
    ".yml",
    ".xml",
    ".html",
    ".htm",
    ".ini",
    ".conf",
    ".rst",
    ".sql",
    ".py",
    ".java",
    ".js",
    ".ts",
    ".go",
    ".sh",
}
_OFFICE_EXTENSIONS = {".docx", ".xlsx", ".pptx"}
# PDF 依赖 PyMuPDF（fitz）提取文本层，见 _pdf_to_text
SUPPORTED_EXTENSIONS = _TEXT_EXTENSIONS | _OFFICE_EXTENSIONS | {".pdf"}
# 图片格式：仅在知识库开启多模态时允许上传，由视觉模型生成描述后入库
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
_IMAGE_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}
# 单文档最多处理的图片数量，避免一次上传触发过多视觉模型调用
MAX_IMAGES_PER_DOC = 20
# 过小的图片多为图标/分隔线，跳过
MIN_IMAGE_BYTES = 2048

_WORD_RE = re.compile(r"[a-zA-Z0-9_.#/:-]{2,}")
_TAG_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.S | re.I)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"[ \t\u3000]+")
_BLANK_RE = re.compile(r"\n{3,}")

DEFAULT_CHUNK_SIZE = 600
DEFAULT_CHUNK_OVERLAP = 80
DEFAULT_CHUNK_STRATEGY = "auto"
# 默认分隔符：段落 → 换行 → 中英文句子边界，参考 WeKnora 的可配置 separators
DEFAULT_SEPARATORS: list[str] = [
    "\n\n",
    "\n",
    "。",
    "！",
    "？",
    "；",
    ". ",
    "! ",
    "? ",
    "; ",
]

# 解析引擎：决定文档如何抽取为纯文本（接口下发给前端渲染）
# 参考 WeKnora：引擎声明各自支持的文件类型，知识库按文件类型配置路由规则；
# 未配置规则的文件类型统一回退到内置解析引擎。
PARSER_ENGINES: list[dict] = [
    {
        "value": "builtin",
        "label": "内置解析",
        "description": "默认引擎，使用本地库解析全部支持格式；PDF 提取文本层并按页输出",
        "file_types": sorted(item.lstrip(".") for item in SUPPORTED_EXTENSIONS),
    },
    {
        "value": "deep",
        "label": "深度解析",
        "description": "PDF 专属：按文本块坐标排序重建阅读顺序，更适合多栏手册与报表",
        "file_types": ["pdf"],
    },
]
# 未配置解析规则的文件类型使用内置解析引擎
DEFAULT_PARSER_ENGINE = "builtin"
# 历史数据中的 auto 视为跟随默认内置解析
_LEGACY_PARSER_ENGINES = {"auto": DEFAULT_PARSER_ENGINE}
PARSER_ENGINE_VALUES = {item["value"] for item in PARSER_ENGINES} | set(_LEGACY_PARSER_ENGINES)
# 可写入按类型路由规则的引擎
ROUTABLE_PARSER_ENGINE_VALUES = {item["value"] for item in PARSER_ENGINES}


def normalize_parser_engine(engine: str | None) -> str:
    """清洗解析引擎名称：空值与历史 auto 统一回退内置解析。"""
    value = (engine or "").strip().lower()
    value = _LEGACY_PARSER_ENGINES.get(value, value)
    return value if value in ROUTABLE_PARSER_ENGINE_VALUES else DEFAULT_PARSER_ENGINE


def normalize_parser_rules(rules: list | None) -> list[dict]:
    """清洗按文件类型配置的解析规则：扩展名去点小写去重，未知类型与引擎丢弃。"""
    cleaned: list[dict] = []
    used: set[str] = set()
    for rule in rules or []:
        file_types = getattr(rule, "file_types", None)
        if file_types is None and isinstance(rule, dict):
            file_types = rule.get("file_types")
        engine = getattr(rule, "engine", None)
        if engine is None and isinstance(rule, dict):
            engine = rule.get("engine")
        engine = normalize_parser_engine(engine)
        if engine not in ROUTABLE_PARSER_ENGINE_VALUES:
            continue
        exts: list[str] = []
        for item in file_types or []:
            ext = str(item).strip().lower().lstrip(".")
            dotted = f".{ext}"
            if not ext or dotted not in SUPPORTED_EXTENSIONS or ext in used or ext in exts:
                continue
            exts.append(ext)
        if not exts:
            continue
        used.update(exts)
        cleaned.append({"file_types": exts, "engine": engine})
    return cleaned


def match_parser_engine(filename: str, rules: list | None) -> str:
    """按文件扩展名匹配解析规则；未命中返回空字符串。"""
    ext = _suffix(filename).lstrip(".")
    if not ext:
        return ""
    for rule in rules or []:
        file_types = getattr(rule, "file_types", None)
        if file_types is None and isinstance(rule, dict):
            file_types = rule.get("file_types") or []
        engine = getattr(rule, "engine", None)
        if engine is None and isinstance(rule, dict):
            engine = rule.get("engine")
        if ext in [str(item).strip().lower().lstrip(".") for item in file_types or []]:
            return normalize_parser_engine(engine)
    return ""


def resolve_parser_engine(filename: str, rules: list | None, requested: str = "") -> str:
    """解析优先级：请求显式指定（非 auto）> 文件类型规则 > 内置解析。"""
    value = (requested or "").strip().lower()
    if value and value not in _LEGACY_PARSER_ENGINES:
        if value not in PARSER_ENGINE_VALUES:
            raise UnsupportedDocument(f"未知的解析引擎：{value}")
        return normalize_parser_engine(value)
    matched = match_parser_engine(filename, rules)
    return matched or DEFAULT_PARSER_ENGINE


# 分块策略：自动按分隔符递归 / 固定长度
CHUNK_STRATEGIES: list[dict[str, str]] = [
    {
        "value": "auto",
        "label": "自动分块",
        "description": "按分隔符递归切分，尽量保持段落与句子完整",
    },
    {
        "value": "fixed",
        "label": "固定长度",
        "description": "严格按分块长度切分，相邻切片保留重叠内容",
    },
]
CHUNK_STRATEGY_VALUES = {item["value"] for item in CHUNK_STRATEGIES}


class UnsupportedDocument(ValueError):
    """不支持的文档格式或文档内容为空。"""


def _suffix(filename: str) -> str:
    name = (filename or "").lower()
    return name[name.rfind(".") :] if "." in name else ""


def _html_to_text(raw: str) -> str:
    text = _TAG_RE.sub(" ", raw)
    text = _HTML_TAG_RE.sub(" ", text)
    return text.replace("&nbsp;", " ").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def _docx_to_text(data: bytes) -> str:
    try:
        from docx import Document
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedDocument("服务器未安装 python-docx，暂不能解析 .docx") from exc
    doc = Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _xlsx_to_text(data: bytes) -> str:
    try:
        from openpyxl import load_workbook
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedDocument("服务器未安装 openpyxl，暂不能解析 .xlsx") from exc
    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    parts: list[str] = []
    for sheet in workbook.worksheets:
        parts.append(f"[工作表] {sheet.title}")
        for row in sheet.iter_rows(values_only=True):
            cells = [str(v).strip() for v in row if v is not None and str(v).strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _pptx_to_text(data: bytes) -> str:
    try:
        from pptx import Presentation
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedDocument("服务器未安装 python-pptx，暂不能解析 .pptx") from exc
    deck = Presentation(io.BytesIO(data))
    parts: list[str] = []
    for index, slide in enumerate(deck.slides, start=1):
        parts.append(f"[第 {index} 页]")
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip():
                parts.append(shape.text_frame.text.strip())
    return "\n".join(parts)


def _pdf_to_text(data: bytes) -> str:
    """PyMuPDF 逐页提取 PDF 文本层；扫描件没有文本层时给出明确提示。"""
    try:
        import fitz
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedDocument("服务器未安装 PyMuPDF，暂不能解析 .pdf") from exc
    try:
        pdf = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001 - 损坏或加密的 PDF
        raise UnsupportedDocument(f"PDF 打开失败：{exc}") from exc
    parts: list[str] = []
    try:
        for index, page in enumerate(pdf, start=1):
            page_text = (page.get_text("text") or "").strip()
            if page_text:
                parts.append(f"[第 {index} 页]\n{page_text}")
    finally:
        pdf.close()
    if not parts:
        raise UnsupportedDocument(
            "PDF 未提取到文本（可能是扫描件或图片版），请改用可复制文本的 PDF 或先转成 docx"
        )
    return "\n\n".join(parts)


def _join_pdf_lines(lines: list[tuple[str, float, float]]) -> str:
    """保留文本块内的原始换行，避免把列表项误合并成一段。"""
    return "\n".join(line[0] for line in lines)


def _order_pdf_blocks(
    blocks: list[tuple[float, float, float, float, str]], page_width: float, page_height: float
) -> list[tuple[float, float, float, float, str]]:
    """识别分栏排版：全宽块作页眉/页脚，其余按「左栏→右栏」排序。"""
    by_position = lambda item: (round(item[1], 1), round(item[0], 1))  # noqa: E731
    if len(blocks) < 4 or page_width <= 0:
        return sorted(blocks, key=by_position)

    # 用非全宽文本块的横向覆盖区间寻找分栏留白（gutter）
    wide_threshold = page_width * 0.6
    intervals = sorted(
        (item[0], item[2])
        for item in blocks
        if (item[2] - item[0]) <= wide_threshold and item[2] > item[0]
    )
    if len(intervals) < 4:
        return sorted(blocks, key=by_position)
    merged: list[list[float]] = []
    for start, end in intervals:
        if merged and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    gap, split = 0.0, None
    for left, right in zip(merged, merged[1:]):
        if right[0] - left[1] > gap:
            gap, split = right[0] - left[1], (left[1] + right[0]) / 2
    if split is None or gap < page_width * 0.05:
        return sorted(blocks, key=by_position)

    tolerance = page_width * 0.02
    left_column: list[tuple[float, float, float, float, str]] = []
    right_column: list[tuple[float, float, float, float, str]] = []
    for item in blocks:
        if item[2] <= split + tolerance:
            left_column.append(item)
        elif item[0] >= split - tolerance:
            right_column.append(item)
    if len(left_column) < 2 or len(right_column) < 2:
        return sorted(blocks, key=by_position)

    column_ids = {id(item) for item in left_column} | {id(item) for item in right_column}
    spanning = [item for item in blocks if id(item) not in column_ids]
    header = sorted(
        [item for item in spanning if (item[1] + item[3]) / 2 < page_height / 2], key=by_position
    )
    footer = sorted(
        [item for item in spanning if (item[1] + item[3]) / 2 >= page_height / 2], key=by_position
    )
    return (
        header
        + sorted(left_column, key=by_position)
        + sorted(right_column, key=by_position)
        + footer
    )


def _pdf_to_text_layout(data: bytes) -> str:
    """深度解析：重建分栏阅读顺序并合并段落，适合手册、论文与报表。"""
    try:
        import fitz
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedDocument("服务器未安装 PyMuPDF，暂不能解析 .pdf") from exc
    try:
        pdf = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001 - 损坏或加密的 PDF
        raise UnsupportedDocument(f"PDF 打开失败：{exc}") from exc
    parts: list[str] = []
    try:
        for index, page in enumerate(pdf, start=1):
            blocks: list[tuple[float, float, float, float, str]] = []
            for block in (page.get_text("dict") or {}).get("blocks", []):
                # block type 0 为文本，图片块不进入文本
                if block.get("type", 0) != 0:
                    continue
                lines = []
                for line in block.get("lines", []):
                    line_text = "".join(
                        str(span.get("text") or "") for span in line.get("spans", [])
                    ).strip()
                    if line_text:
                        line_bbox = [float(value) for value in line.get("bbox", (0, 0, 0, 0))]
                        lines.append((line_text, line_bbox[0], line_bbox[2]))
                if not lines:
                    continue
                bbox = [float(value) for value in block.get("bbox", (0, 0, 0, 0))]
                blocks.append((bbox[0], bbox[1], bbox[2], bbox[3], _join_pdf_lines(lines)))
            ordered = _order_pdf_blocks(blocks, float(page.rect.width), float(page.rect.height))
            page_text = "\n\n".join(item[4] for item in ordered).strip()
            if page_text:
                parts.append(f"[第 {index} 页]\n{page_text}")
    finally:
        pdf.close()
    if not parts:
        raise UnsupportedDocument(
            "PDF 未提取到文本（可能是扫描件或图片版），请改用可复制文本的 PDF 或先转成 docx"
        )
    return "\n\n".join(parts)


def extract_text(filename: str, data: bytes, engine: str = DEFAULT_PARSER_ENGINE) -> str:
    """把上传文件解析成纯文本；不支持的类型抛出 UnsupportedDocument。

    engine 决定解析方式（参考 WeKnora 的解析引擎设置）：
    builtin 使用本地库解析全部支持格式（PDF 提取文本层），
    deep 对 PDF 按文本块坐标重建阅读顺序，其余格式与内置一致。
    """
    suffix = _suffix(filename)
    if suffix not in SUPPORTED_EXTENSIONS:
        raise UnsupportedDocument(
            f"暂不支持 {suffix or '该'} 格式，已支持："
            "txt / md / csv / json / log / html / docx / xlsx / pptx / pdf"
        )
    engine = (engine or DEFAULT_PARSER_ENGINE).strip().lower()
    engine = _LEGACY_PARSER_ENGINES.get(engine, engine)
    if engine not in PARSER_ENGINE_VALUES:
        raise UnsupportedDocument(f"未知的解析引擎：{engine}")
    if suffix == ".pdf":
        text = _pdf_to_text_layout(data) if engine == "deep" else _pdf_to_text(data)
    elif suffix in _OFFICE_EXTENSIONS:
        if suffix == ".docx":
            text = _docx_to_text(data)
        elif suffix == ".xlsx":
            text = _xlsx_to_text(data)
        else:
            text = _pptx_to_text(data)
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            try:
                text = data.decode("gb18030")
            except UnicodeDecodeError as exc:
                raise UnsupportedDocument("文件编码无法识别，请转成 UTF-8 后重新上传") from exc
        if suffix in (".html", ".htm"):
            text = _html_to_text(text)
        elif suffix == ".json":
            try:
                text = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
            except Exception:  # noqa: BLE001 - 非标准 JSON 按纯文本处理
                pass
    text = _SPACE_RE.sub(" ", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = _BLANK_RE.sub("\n\n", text).strip()
    if not text:
        raise UnsupportedDocument("文档内容为空，无法入库")
    return text


def is_image_file(filename: str) -> bool:
    return _suffix(filename) in IMAGE_EXTENSIONS


# ---------- 网页导入（参考 WeKnora：提交 URL 抓取正文后按文档入库） ----------
MAX_WEBPAGE_BYTES = 10 * 1024 * 1024
WEBPAGE_TIMEOUT_SECONDS = 20.0
_WEBPAGE_UA = "Mozilla/5.0 (compatible; Weftrix-KnowledgeBot/1.0)"
# 噪声标签连同内容整体移除（脚本、样式、表单控件等不可检索内容）
_WEBPAGE_NOISE_RE = re.compile(
    r"<(script|style|noscript|template|svg|iframe|canvas|select|button|form|head)\b[^>]*>.*?</\1>",
    re.S | re.I,
)
# 块级标签转换为换行，保持正文的段落与标题结构
_WEBPAGE_BLOCK_RE = re.compile(
    r"</?(?:p|div|section|article|aside|header|footer|main|nav|h[1-6]|li|ul|ol|table|thead|tbody"
    r"|tr|td|th|blockquote|pre|figure|figcaption|dl|dt|dd|hr|br)\b[^>]*>",
    re.I,
)
_WEBPAGE_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
# 正文容器：优先取 <main> / <article>，避免把导航、侧边栏和页脚当作正文入库
_WEBPAGE_MAIN_RE = re.compile(r"<main\b[^>]*>(.*?)</main>", re.S | re.I)
_WEBPAGE_ARTICLE_RE = re.compile(r"<article\b[^>]*>(.*?)</article>", re.S | re.I)


def extract_webpage_title(raw_html: str) -> str:
    """提取网页 <title> 并清理标签与空白；无标题返回空串。"""
    match = _WEBPAGE_TITLE_RE.search(raw_html)
    if not match:
        return ""
    title = html.unescape(_HTML_TAG_RE.sub(" ", match.group(1)))
    return re.sub(r"\s+", " ", title).strip()[:200]


def webpage_to_text(raw_html: str) -> str:
    """把网页 HTML 提取为正文纯文本：去脚本样式、块级标签转行、实体解码。

    文档站通常把正文放在 <main>/<article> 中，优先只取该容器，
    避免导航、侧边栏、页脚等站点框架内容进入切片。
    """
    content = raw_html
    for pattern in (_WEBPAGE_MAIN_RE, _WEBPAGE_ARTICLE_RE):
        match = pattern.search(raw_html)
        if match and match.group(1).strip():
            content = match.group(1)
            break
    text = _WEBPAGE_NOISE_RE.sub(" ", content)
    text = _WEBPAGE_BLOCK_RE.sub("\n", text)
    text = _HTML_TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = _SPACE_RE.sub(" ", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = _BLANK_RE.sub("\n\n", text)
    return text.strip()


def parse_webpage(raw_html: str) -> tuple[str, str]:
    """提取网页 (标题, 正文)；正文为空抛 UnsupportedDocument。"""
    title = extract_webpage_title(raw_html)
    text = webpage_to_text(raw_html)
    if not text:
        raise UnsupportedDocument("未能从网页中提取到正文内容")
    return title, text


async def fetch_webpage(
    url: str, *, transport: Any = None
) -> tuple[str, str, int]:
    """抓取网页，返回 (最终 URL, HTML 文本, 字节数)。

    仅允许 http/https；跟随重定向，超时 20 秒，最大 10MB（与上传上限一致）。
    transport 供测试注入 httpx.MockTransport。
    """
    import httpx

    url = (url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        raise UnsupportedDocument("请输入以 http:// 或 https:// 开头的网页地址")
    headers = {
        "User-Agent": _WEBPAGE_UA,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    try:
        async with httpx.AsyncClient(
            follow_redirects=True, timeout=WEBPAGE_TIMEOUT_SECONDS, transport=transport
        ) as client:
            response = await client.get(url, headers=headers)
    except httpx.HTTPError as exc:
        raise UnsupportedDocument(f"网页抓取失败：{exc}") from exc
    if response.status_code >= 400:
        raise UnsupportedDocument(f"网页返回状态码 {response.status_code}，无法导入")
    if len(response.content) > MAX_WEBPAGE_BYTES:
        raise UnsupportedDocument("网页内容超过 10MB，无法导入")
    raw_html = response.text
    if not raw_html.strip():
        raise UnsupportedDocument("网页内容为空，无法导入")
    return str(response.url), raw_html, len(response.content)


def image_mime(filename: str) -> str:
    return _IMAGE_MIME.get(_suffix(filename), "image/png")


def _pdf_images(data: bytes) -> list[tuple[bytes, str]]:
    try:
        import fitz
    except Exception:  # noqa: BLE001 - 未安装则直接跳过图片抽取
        return []
    items: list[tuple[bytes, str]] = []
    try:
        pdf = fitz.open(stream=data, filetype="pdf")
    except Exception:  # noqa: BLE001 - 损坏的 PDF 交给文本解析报错
        return []
    seen: set[int] = set()
    try:
        for page in pdf:
            for info in page.get_images(full=True):
                xref = int(info[0])
                if xref in seen:
                    continue
                seen.add(xref)
                try:
                    image = pdf.extract_image(xref)
                except Exception:  # noqa: BLE001 - 个别损坏图片跳过
                    continue
                payload = (image or {}).get("image")
                if payload:
                    ext = str((image or {}).get("ext") or "png").lower()
                    items.append((payload, f"image/{'jpeg' if ext == 'jpg' else ext}"))
    finally:
        pdf.close()
    return items


def _zip_images(data: bytes, prefix: str) -> list[tuple[bytes, str]]:
    """从 docx/pptx/xlsx 的 zip 包中提取内嵌图片。"""
    items: list[tuple[bytes, str]] = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in archive.namelist():
                lower = name.lower()
                if not lower.startswith(prefix):
                    continue
                ext = "." + lower.rsplit(".", 1)[-1] if "." in lower else ""
                if ext not in IMAGE_EXTENSIONS:
                    continue
                try:
                    items.append((archive.read(name), _IMAGE_MIME.get(ext, "image/png")))
                except Exception:  # noqa: BLE001 - 损坏条目跳过
                    continue
    except zipfile.BadZipFile:
        return []
    return items


def extract_images(
    filename: str, data: bytes, max_images: int = MAX_IMAGES_PER_DOC
) -> list[tuple[bytes, str]]:
    """抽取文档内嵌图片或图片文件本身，返回 (bytes, mime) 列表。

    过滤小图标、按内容去重，并限制单文档图片数量，避免视觉模型调用过多。
    """
    suffix = _suffix(filename)
    if suffix in IMAGE_EXTENSIONS:
        raw = [(data, image_mime(filename))]
    elif suffix == ".pdf":
        raw = _pdf_images(data)
    elif suffix == ".docx":
        raw = _zip_images(data, "word/media/")
    elif suffix == ".pptx":
        raw = _zip_images(data, "ppt/media/")
    elif suffix == ".xlsx":
        raw = _zip_images(data, "xl/media/")
    else:
        raw = []

    result: list[tuple[bytes, str]] = []
    seen: set[str] = set()
    for payload, mime in raw:
        if len(payload) < MIN_IMAGE_BYTES:
            continue
        digest = hashlib.sha1(payload).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        result.append((payload, mime))
        if len(result) >= max_images:
            break
    return result


def normalize_separators(separators: list[str] | None) -> list[str]:
    """清洗分隔符：支持前端传入 \\n 字面量，去空去重；为空时回退默认值。"""
    cleaned: list[str] = []
    for item in separators or []:
        value = str(item).replace("\\n", "\n").replace("\\t", "\t")
        value = value.replace("\\r", "\r")
        if value and value not in cleaned:
            cleaned.append(value)
    return cleaned or list(DEFAULT_SEPARATORS)


def _fixed_split(text: str, chunk_size: int, overlap: int) -> list[str]:
    """固定长度窗口切分，相邻窗口重叠 overlap 个字符。"""
    step = max(1, chunk_size - overlap)
    chunks: list[str] = []
    start = 0
    total = len(text)
    while start < total:
        piece = text[start : start + chunk_size].strip()
        if piece:
            chunks.append(piece)
        if start + chunk_size >= total:
            break
        start += step
    return chunks


def _recursive_split(text: str, chunk_size: int, overlap: int, separators: list[str]) -> list[str]:
    """按分隔符优先级递归切分，再聚合到不超过 chunk_size，最后补重叠。"""
    pieces: list[str] = [text]
    for separator in separators:
        next_pieces: list[str] = []
        for piece in pieces:
            if len(piece) <= chunk_size:
                next_pieces.append(piece)
                continue
            next_pieces.extend(part for part in piece.split(separator) if part.strip())
        pieces = next_pieces
        if all(len(piece) <= chunk_size for piece in pieces):
            break

    merged: list[str] = []
    current = ""
    for piece in pieces:
        piece = piece.strip()
        if not piece:
            continue
        if len(piece) > chunk_size:
            if current:
                merged.append(current)
                current = ""
            merged.extend(_fixed_split(piece, chunk_size, 0))
            continue
        candidate = f"{current}\n{piece}" if current else piece
        if current and len(candidate) > chunk_size:
            merged.append(current)
            current = piece
        else:
            current = candidate
    if current.strip():
        merged.append(current.strip())

    chunks: list[str] = []
    for index, chunk in enumerate(merged):
        if index and overlap > 0:
            tail = merged[index - 1][-overlap:]
            if tail and not chunk.startswith(tail):
                chunk = f"{tail}{chunk}"
        chunks.append(chunk)
    return chunks


def split_text(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
    separators: list[str] | None = None,
    strategy: str = DEFAULT_CHUNK_STRATEGY,
) -> list[str]:
    """按知识库配置切分文本：自动分块保语义，固定长度严格控长。"""
    chunk_size = max(50, int(chunk_size or DEFAULT_CHUNK_SIZE))
    overlap = max(0, min(int(overlap or 0), chunk_size - 1))
    strategy = (strategy or DEFAULT_CHUNK_STRATEGY).strip().lower()
    if strategy == "fixed":
        chunks = _fixed_split(text, chunk_size, overlap)
    else:
        chunks = _recursive_split(
            text, chunk_size, overlap, normalize_separators(separators)
        )
    return [chunk for chunk in chunks if chunk.strip()]


def tokenize(text: str) -> list[str]:
    """查询/切片分词：英文数字按词，中文按 2-gram（单字中文单独保留）。

    配置项、URL 等标识符保留完整词，同时拆出 ``_ . / : -`` 分隔的子词，
    使 ``log_server_meta`` 这类页面 slug 也能命中正文中的 server/meta。
    """
    lowered = (text or "").lower()
    tokens = _WORD_RE.findall(lowered)
    for token in list(tokens):
        parts = [part for part in re.split(r"[._/:@#-]+", token) if len(part) >= 2]
        if len(parts) > 1:
            tokens.extend(parts)
    cjk_runs = re.findall(r"[\u4e00-\u9fff]+", lowered)
    for run in cjk_runs:
        if len(run) == 1:
            tokens.append(run)
            continue
        tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return tokens


def _term_counts(text: str) -> Counter:
    return Counter(tokenize(text))


def kb_type_label(value: str) -> str:
    return KB_TYPE_LABELS.get(value or "document", "文档类型")


def _score_rows(
    rows: list[tuple], query_tokens: list[str], phrase: str, total: int
) -> list[tuple[float, dict]]:
    """关键词打分：分词命中 + IDF + 覆盖率 + 短语命中。"""
    doc_freq: Counter = Counter()
    prepared: list[tuple] = []
    for row, counts, matched in rows:
        for token in matched:
            doc_freq[token] += 1
        prepared.append((row, counts, matched))

    scored: list[tuple[float, dict]] = []
    for row, counts, matched in prepared:
        if not matched:
            continue
        score = 0.0
        for token in matched:
            idf = math.log((max(total, 1) + 1) / (doc_freq[token] + 1)) + 1.0
            score += (1.0 + math.log(counts[token])) * idf
        score += 2.5 * (len(matched) / len(query_tokens))
        if len(phrase) >= 4 and phrase in str(row["text"]).lower():
            score += 4.0
        scored.append((score, row))
    return [(score, item) for score, item in scored]


def _document_keyword_hits(
    db, query: str, kbs: list, top_k: int, max_chunks: int
) -> tuple[list[tuple[float, dict]], int]:
    """文档类知识库的关键词检索（原有实现，保持可解释性）。"""
    from ..models import KnowledgeChunk, KnowledgeDocument

    if not kbs:
        return [], 0
    ids = [kb.id for kb in kbs]
    rows = (
        db.query(KnowledgeChunk, KnowledgeDocument.filename, KnowledgeDocument.title)
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.doc_id)
        .filter(KnowledgeChunk.kb_id.in_(ids))
        .limit(max_chunks)
        .all()
    )
    if not rows:
        return [], 0
    query_tokens = [t for t in dict.fromkeys(tokenize(query)) if t.strip()]
    if not query_tokens:
        return [], len(rows)
    prepared = []
    for chunk, filename, title in rows:
        counts = _term_counts(chunk.content)
        matched = {t for t in query_tokens if t in counts}
        prepared.append(
            (
                {
                    "chunk_id": chunk.id,
                    "kb_id": chunk.kb_id,
                    "doc_id": chunk.doc_id,
                    "doc_title": title or filename,
                    "filename": filename,
                    "ordinal": chunk.ordinal,
                    "content": chunk.content,
                    "question": "",
                    "kb_type": "document",
                    "retrieval": "keyword",
                    "matched_terms": sorted(matched),
                    "text": chunk.content,
                },
                counts,
                matched,
            )
        )
    scored = _score_rows(prepared, query_tokens, query.lower(), len(prepared))
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored[: max(1, top_k)], len(rows)


def _qa_keyword_hits(
    db, query: str, kbs: list, top_k: int
) -> tuple[list[tuple[float, dict]], int]:
    """问答类知识库的关键词检索：问题权重更高，命中返回答案。"""
    from ..models import KnowledgeQaPair

    if not kbs:
        return [], 0
    pairs = (
        db.query(KnowledgeQaPair)
        .filter(KnowledgeQaPair.kb_id.in_([kb.id for kb in kbs]))
        .limit(20000)
        .all()
    )
    if not pairs:
        return [], 0
    query_tokens = [t for t in dict.fromkeys(tokenize(query)) if t.strip()]
    if not query_tokens:
        return [], len(pairs)
    prepared = []
    for pair in pairs:
        text = f"{pair.question}\n{pair.answer}"
        # 问题命中的权重要高于答案（问句更接近用户查询）
        counts = _term_counts(text)
        for token, value in _term_counts(pair.question).items():
            counts[token] += value * 2
        matched = {t for t in query_tokens if t in counts}
        prepared.append(
            (
                {
                    "chunk_id": pair.id,
                    "kb_id": pair.kb_id,
                    "doc_id": pair.id,
                    "doc_title": pair.question[:60],
                    "filename": "问答对",
                    "ordinal": 0,
                    "content": pair.answer,
                    "question": pair.question,
                    "kb_type": "qa",
                    "retrieval": "keyword",
                    "matched_terms": sorted(matched),
                    "text": text,
                },
                counts,
                matched,
            )
        )
    scored = _score_rows(prepared, query_tokens, query.lower(), len(prepared))
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored[: max(1, top_k)], len(pairs)


def _chunk_object(kb, doc, chunk, vector: list[float]) -> dict[str, Any]:
    return {
        "id": weaviate_store.object_id(chunk.id),
        "vector": vector,
        "properties": {
            "kb_id": kb.id,
            "kb_type": kb.kb_type or "document",
            "doc_id": doc.id,
            "chunk_id": chunk.id,
            "title": doc.title or doc.filename or "",
            "filename": doc.filename or "",
            "question": "",
            "content": chunk.content,
            "ordinal": int(chunk.ordinal or 0),
        },
    }


def _qa_object(kb, pair, vector: list[float]) -> dict[str, Any]:
    return {
        "id": weaviate_store.object_id(pair.id),
        "vector": vector,
        "properties": {
            "kb_id": kb.id,
            "kb_type": "qa",
            "doc_id": pair.id,
            "chunk_id": pair.id,
            "title": pair.question[:60],
            "filename": "问答对",
            "question": pair.question,
            "content": pair.answer,
            "ordinal": 0,
        },
    }


def _vector_cfg(db, kb) -> Any:
    """返回知识库可用的嵌入模型配置；不可用时抛 EmbeddingError。"""
    if not kb.embedding_model_id:
        raise embedding.EmbeddingError("知识库未选择嵌入模型")
    return embedding.resolve_model(db, kb.embedding_model_id)


def index_document(db, kb, doc, chunks: list) -> tuple[str, str]:
    """把文档切片写入向量库，返回 (vector_status, vector_error)。"""
    if not kb.embedding_model_id:
        return "skipped", "知识库未选择嵌入模型，仅支持关键词检索"
    if not weaviate_store.enabled():
        return "skipped", "未配置向量库地址，仅支持关键词检索"
    try:
        cfg = _vector_cfg(db, kb)
        texts = [chunk.content for chunk in chunks]
        vectors = embedding.embed_texts(cfg, texts)
        objects = [
            _chunk_object(kb, doc, chunk, vector)
            for chunk, vector in zip(chunks, vectors)
        ]
        weaviate_store.upsert_objects(weaviate_store.class_name(kb.id), objects)
        return "indexed", ""
    except (embedding.EmbeddingError, weaviate_store.VectorStoreError) as exc:
        log.warning("知识库 %s 文档 %s 向量化失败: %s", kb.id, doc.id, exc)
        return "failed", str(exc)[:500]
    except Exception as exc:  # noqa: BLE001 - 向量化失败不影响文档入库
        log.warning("知识库 %s 文档 %s 向量化异常: %s", kb.id, doc.id, exc)
        return "failed", f"向量化异常：{exc}"[:500]


def index_qa_pair(db, kb, pair) -> tuple[str, str]:
    """把单条问答对写入向量库。"""
    if not kb.embedding_model_id or not weaviate_store.enabled():
        return "skipped", ""
    try:
        cfg = _vector_cfg(db, kb)
        vector = embedding.embed_query(cfg, f"{pair.question}\n{pair.answer}")
        weaviate_store.upsert_objects(
            weaviate_store.class_name(kb.id), [_qa_object(kb, pair, vector)]
        )
        return "indexed", ""
    except (embedding.EmbeddingError, weaviate_store.VectorStoreError) as exc:
        log.warning("知识库 %s 问答对 %s 向量化失败: %s", kb.id, pair.id, exc)
        return "failed", str(exc)[:500]
    except Exception as exc:  # noqa: BLE001
        log.warning("知识库 %s 问答对 %s 向量化异常: %s", kb.id, pair.id, exc)
        return "failed", f"向量化异常：{exc}"[:500]


def delete_document_vectors(kb_id: str, doc_id: str) -> None:
    if not weaviate_store.enabled():
        return
    try:
        weaviate_store.delete_by_doc(weaviate_store.class_name(kb_id), doc_id)
    except weaviate_store.VectorStoreError as exc:
        log.warning("删除文档 %s 向量失败: %s", doc_id, exc)


def delete_qa_vector(kb_id: str, pair_id: str) -> None:
    if not weaviate_store.enabled():
        return
    try:
        weaviate_store.delete_object(weaviate_store.class_name(kb_id), pair_id)
    except weaviate_store.VectorStoreError as exc:
        log.warning("删除问答对 %s 向量失败: %s", pair_id, exc)


def drop_kb_vectors(kb_id: str) -> None:
    if not weaviate_store.enabled():
        return
    try:
        weaviate_store.delete_class(weaviate_store.class_name(kb_id))
    except weaviate_store.VectorStoreError as exc:
        log.warning("删除知识库 %s 向量集合失败: %s", kb_id, exc)


def _vector_hits(db, kb, query: str, top_k: int) -> list[tuple[float, dict]]:
    """向量检索；失败抛出异常，由上层降级为关键词。"""
    cfg = _vector_cfg(db, kb)
    vector = embedding.embed_query(cfg, query)
    rows = weaviate_store.near_vector(
        weaviate_store.class_name(kb.id), vector, max(1, top_k)
    )
    hits: list[tuple[float, dict]] = []
    for row in rows:
        if str(row.get("kb_id") or "") != kb.id:
            continue
        similarity = float(row.get("similarity") or 0.0)
        if similarity < MIN_VECTOR_SCORE:
            continue
        is_qa = (row.get("kb_type") or kb.kb_type) == "qa"
        try:
            ordinal = int(row.get("ordinal") or 0)
        except (TypeError, ValueError):
            ordinal = 0
        hits.append(
            (
                similarity,
                {
                    "chunk_id": str(row.get("chunk_id") or ""),
                    "kb_id": kb.id,
                    "doc_id": str(row.get("doc_id") or ""),
                    "doc_title": str(row.get("title") or row.get("filename") or ""),
                    "filename": str(row.get("filename") or ""),
                    "ordinal": ordinal,
                    "content": str(row.get("content") or ""),
                    "question": str(row.get("question") or "") if is_qa else "",
                    "kb_type": "qa" if is_qa else "document",
                    "retrieval": "vector",
                    "matched_terms": [],
                    "raw_score": round(similarity, 4),
                },
            )
        )
    hits.sort(key=lambda item: item[0], reverse=True)
    return hits


def _empty(question: str, kbs: list) -> dict:
    return {
        "question": question,
        "hits": [],
        "scanned": 0,
        "mode": "keyword",
        "knowledge_bases": [{"id": kb.id, "name": kb.name} for kb in kbs],
    }


def search(
    db,
    question: str,
    kb_ids: list[str] | None = None,
    top_k: int = 5,
    max_chunks: int = 20000,
    use_vector: bool = True,
) -> dict:
    """在指定（或全部启用）知识库中检索，返回带来源引用的切片/问答列表。

    有嵌入模型且向量库可用时优先向量检索，失败自动退回关键词检索。
    """
    from ..models import KnowledgeBase

    query = (question or "").strip()
    if not query:
        return {"question": query, "hits": [], "scanned": 0, "mode": "keyword", "knowledge_bases": []}

    kb_query = db.query(KnowledgeBase)
    if kb_ids is None:
        kb_query = kb_query.filter(KnowledgeBase.enabled.is_(True))
    elif not kb_ids:
        # 明确限定但没有任何有效知识库：返回空，避免退化成全库检索
        return _empty(query, [])
    else:
        kb_query = kb_query.filter(KnowledgeBase.id.in_(kb_ids))
    kbs = kb_query.all()
    if not kbs:
        return _empty(query, [])

    document_kbs = [kb for kb in kbs if (kb.kb_type or "document") != "qa"]
    qa_kbs = [kb for kb in kbs if (kb.kb_type or "document") == "qa"]

    doc_scored, doc_scanned = _document_keyword_hits(db, query, document_kbs, top_k, max_chunks)
    qa_scored, qa_scanned = _qa_keyword_hits(db, query, qa_kbs, top_k)
    keyword_by_kb: dict[str, list[tuple[float, dict]]] = {}
    for score, item in doc_scored + qa_scored:
        keyword_by_kb.setdefault(item["kb_id"], []).append((score, item))

    final: list[tuple[float, dict]] = []
    sources: set[str] = set()
    vector_attempted = False
    for kb in kbs:
        vector_scored: list[tuple[float, dict]] = []
        if use_vector and kb.embedding_model_id and weaviate_store.enabled():
            vector_attempted = True
            try:
                vector_scored = _vector_hits(db, kb, query, top_k)
            except (embedding.EmbeddingError, weaviate_store.VectorStoreError) as exc:
                log.warning("知识库 %s 向量检索失败，退回关键词: %s", kb.id, exc)
            except Exception as exc:  # noqa: BLE001
                log.warning("知识库 %s 向量检索异常，退回关键词: %s", kb.id, exc)
        if vector_scored:
            final.extend(vector_scored)
            sources.add("vector")
        else:
            keyword_scored = keyword_by_kb.get(kb.id, [])
            final.extend(keyword_scored)
            if keyword_scored:
                sources.add("keyword")

    if not final:
        mode = "vector" if vector_attempted and not sources else "keyword"
        return {
            "question": query,
            "hits": [],
            "scanned": doc_scanned + qa_scanned,
            "mode": mode,
            "knowledge_bases": [{"id": kb.id, "name": kb.name} for kb in kbs],
        }

    best = max(score for score, _ in final) or 1.0
    final.sort(key=lambda item: item[0], reverse=True)
    hits = []
    for score, item in final[: max(1, top_k)]:
        row = dict(item)
        row.pop("text", None)
        row["score"] = round(score / best, 4) if (score / best) <= 1 else 1.0
        row.setdefault("raw_score", round(score, 4))
        hits.append(row)

    if sources == {"vector"}:
        mode = "vector"
    elif sources == {"keyword"}:
        mode = "keyword"
    else:
        mode = "hybrid"
    return {
        "question": query,
        "hits": hits,
        "scanned": doc_scanned + qa_scanned,
        "mode": mode,
        "knowledge_bases": [{"id": kb.id, "name": kb.name} for kb in kbs],
    }

