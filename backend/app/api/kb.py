"""平台自有知识库 API：知识库 CRUD、文档入库、切片预览与检索。

与「第三方知识库对接」互补：文档落在平台本地库，无需外部 RAG 服务；
Agent 侧通过 kb_search 的 ``own:<kb_id>`` 作用域直接复用本模块的检索能力。
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import settings
from ..database import SessionLocal
from ..core import embedding, vlm as vlm_service, weaviate_store
from ..core.document_preview import build_preview
from ..core.own_kb import (
    CHUNK_STRATEGIES,
    CHUNK_STRATEGY_VALUES,
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    DEFAULT_CHUNK_STRATEGY,
    DEFAULT_PARSER_ENGINE,
    DEFAULT_SEPARATORS,
    IMAGE_EXTENSIONS,
    KB_TYPES,
    MAX_IMAGES_PER_DOC,
    PARSER_ENGINES,
    PARSER_ENGINE_VALUES,
    SUPPORTED_EXTENSIONS,
    UnsupportedDocument,
    delete_document_vectors,
    delete_qa_vector,
    drop_kb_vectors,
    extract_images,
    extract_text,
    fetch_webpage,
    index_document,
    index_qa_pair,
    is_image_file,
    kb_type_label,
    normalize_parser_engine,
    normalize_parser_rules,
    resolve_parser_engine,
    normalize_separators,
    parse_webpage,
    search,
    split_text,
)
from ..core.rbac import scope_union, user_codes
from ..core.security import require_auth
from ..database import get_db
from ..models import (
    KnowledgeBase,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeQaPair,
    ModelConfig,
)
from ..schemas import (
    OwnKnowledgeBaseIn,
    OwnKnowledgeBaseListOut,
    OwnKnowledgeBaseOut,
    OwnKnowledgeChunkListOut,
    OwnKnowledgeChunkOut,
    OwnKnowledgeDocumentListOut,
    OwnKnowledgeDocumentOut,
    OwnKnowledgeEmbeddingModelOut,
    OwnKnowledgeKbTypeOut,
    OwnKnowledgeMetaOut,
    OwnKnowledgeOptionOut,
    OwnKnowledgeQaIn,
    OwnKnowledgeQaListOut,
    OwnKnowledgeQaOut,
    OwnKnowledgeReparseIn,
    OwnKnowledgeSearchIn,
    OwnKnowledgeSearchOut,
    OwnKnowledgeVectorOut,
    OwnKnowledgeVisionModelOut,
    OwnKnowledgeWebpageIn,
)

router = APIRouter(prefix="/api/kb", tags=["knowledge-base"])

MAX_UPLOAD_BYTES = 10 * 1024 * 1024

logger = logging.getLogger(__name__)

# 原文下载的响应类型：content_type 入库时截断到 64 字符（docx 等长 MIME 会被截断），
# 按扩展名兜底映射，保证前端拿到的 blob 类型正确
_FILE_MIMES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".txt": "text/plain",
    ".md": "text/markdown",
}


def _kb_file_path(doc: KnowledgeDocument) -> Path:
    """原文存储路径：data/kb_files/<doc_id><扩展名>（doc_id 为 uuid，无路径注入风险）。"""
    suffix = Path(doc.filename or "").suffix.lower()
    return settings.kb_files_dir / f"{doc.id}{suffix}"


def _save_kb_file(doc: KnowledgeDocument, data: bytes) -> None:
    """保留上传原文供在线预览；失败仅记日志，不影响入库主流程。"""
    try:
        _kb_file_path(doc).write_bytes(data)
    except OSError:
        logger.exception("知识库文档 %s 原文保存失败，预览将退回切片文本", doc.id)


def _delete_kb_file(doc_id: str) -> None:
    """删除文档时清理原文（扩展名不固定，按 doc_id 前缀清理）。"""
    for leftover in settings.kb_files_dir.glob(f"{doc_id}.*"):
        try:
            leftover.unlink(missing_ok=True)
        except OSError:
            logger.warning("知识库文档 %s 原文清理失败", doc_id, exc_info=True)


def _get_kb(db: Session, kb_id: str) -> KnowledgeBase:
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None:
        raise HTTPException(status_code=404, detail="知识库不存在")
    return kb


def _kb_scope(db: Session, username: str, *, write: bool) -> tuple[bool, set[str]]:
    """当前用户的知识库授权范围：写入只认 manage，读取同时识别 read。"""
    codes = user_codes(db, username)
    if write:
        return scope_union(codes, "knowledge_base.manage")
    return scope_union(codes, "knowledge_base.read", "knowledge_base.manage")


def _assert_kb_access(db: Session, username: str, kb_id: str, *, write: bool = False) -> None:
    """资源级校验：仅授权了部分知识库的用户不能越权访问其他知识库。"""
    all_granted, ids = _kb_scope(db, username, write=write)
    if not all_granted and kb_id not in ids:
        raise HTTPException(
            status_code=403,
            detail=f"权限不足：未获得知识库 {kb_id} 的{'管理' if write else '查看'}授权",
        )


def _stats(db: Session, kb_ids: list[str]) -> dict[str, dict[str, int]]:
    """批量统计各知识库的文档数、切片数与问答对数。"""
    if not kb_ids:
        return {}
    docs = dict(
        db.query(KnowledgeDocument.kb_id, func.count(KnowledgeDocument.id))
        .filter(KnowledgeDocument.kb_id.in_(kb_ids))
        .group_by(KnowledgeDocument.kb_id)
        .all()
    )
    chunks = dict(
        db.query(KnowledgeChunk.kb_id, func.count(KnowledgeChunk.id))
        .filter(KnowledgeChunk.kb_id.in_(kb_ids))
        .group_by(KnowledgeChunk.kb_id)
        .all()
    )
    qa_pairs = dict(
        db.query(KnowledgeQaPair.kb_id, func.count(KnowledgeQaPair.id))
        .filter(KnowledgeQaPair.kb_id.in_(kb_ids))
        .group_by(KnowledgeQaPair.kb_id)
        .all()
    )
    return {
        kb_id: {
            "document_count": int(docs.get(kb_id) or 0),
            "chunk_count": int(chunks.get(kb_id) or 0),
            "qa_count": int(qa_pairs.get(kb_id) or 0),
        }
        for kb_id in kb_ids
    }


def _kb_out(kb: KnowledgeBase, stats: dict[str, int] | None = None) -> OwnKnowledgeBaseOut:
    stats = stats or {}
    return OwnKnowledgeBaseOut(
        id=kb.id,
        name=kb.name,
        description=kb.description,
        enabled=kb.enabled,
        kb_type=kb.kb_type or "document",
        kb_type_label=kb_type_label(kb.kb_type),
        embedding_model_id=kb.embedding_model_id or "",
        embedding_model=kb.embedding_model or "",
        has_vector=bool(kb.embedding_model_id and weaviate_store.enabled()),
        chunk_size=kb.chunk_size or DEFAULT_CHUNK_SIZE,
        chunk_overlap=kb.chunk_overlap or 0,
        chunk_strategy=kb.chunk_strategy or DEFAULT_CHUNK_STRATEGY,
        separators=list(kb.separators or []),
        parser_engine=normalize_parser_engine(kb.parser_engine),
        parser_engine_rules=normalize_parser_rules(kb.parser_engine_rules),
        enable_multimodal=bool(kb.enable_multimodal),
        vlm_model_id=kb.vlm_model_id or "",
        vlm_model=kb.vlm_model or "",
        created_by=kb.created_by,
        document_count=stats.get("document_count", 0),
        chunk_count=stats.get("chunk_count", 0),
        qa_count=stats.get("qa_count", 0),
        created_at=kb.created_at,
        updated_at=kb.updated_at,
    )


def _resolve_embedding(db: Session, model_id: str) -> tuple[str, str]:
    """校验嵌入模型并返回 (id, model 名)；空字符串表示不启用向量。"""
    model_id = (model_id or "").strip()
    if not model_id:
        return "", ""
    try:
        row = embedding.resolve_model(db, model_id)
    except embedding.EmbeddingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if row is None:
        raise HTTPException(status_code=400, detail="所选嵌入模型不存在，请重新选择")
    if not embedding.is_embedding_model(row.model):
        raise HTTPException(
            status_code=400, detail=f"模型 {row.model} 不是嵌入模型，请选择 Embedding 模型"
        )
    return row.id, row.model


def _resolve_vlm(
    db: Session, enabled: bool, model_id: str
) -> tuple[bool, str, str]:
    """校验多模态配置并返回 (是否开启, 模型 id, 模型名)。"""
    if not enabled:
        return False, "", ""
    model_id = (model_id or "").strip()
    if not model_id:
        raise HTTPException(status_code=400, detail="开启多模态需要选择视觉模型（VLM）")
    row = db.get(ModelConfig, model_id)
    if row is None:
        raise HTTPException(status_code=400, detail="所选视觉模型不存在，请重新选择")
    if not vlm_service.is_vision_model(row.model):
        raise HTTPException(
            status_code=400,
            detail=f"模型 {row.model} 不支持图像理解，请选择带视觉能力的模型（如 qwen-vl、gpt-4o、glm-4v）",
        )
    if not (row.base_url or "").strip():
        raise HTTPException(status_code=400, detail=f"视觉模型 {row.name} 未配置 base_url")
    return True, row.id, row.model


async def _caption_images(
    db: Session, kb: KnowledgeBase, images: list[tuple[bytes, str]]
) -> tuple[list[str], list[str]]:
    """逐个调用视觉模型生成图片描述，返回 (描述列表, 失败原因列表)。"""
    model = db.get(ModelConfig, kb.vlm_model_id) if kb.vlm_model_id else None
    if model is None:
        raise HTTPException(
            status_code=400, detail="知识库未配置可用的视觉模型，请在知识库设置中重新选择"
        )
    captions: list[str] = []
    errors: list[str] = []
    for payload, mime in images:
        try:
            caption = await vlm_service.describe_image(model, payload, mime)
        except vlm_service.VlmError as exc:
            errors.append(str(exc))
            continue
        captions.append(caption)
    return captions, errors


def _parse_separators(raw: str) -> list[str] | None:
    """解析前端提交的分隔符：JSON 数组或逗号分隔字符串；空串表示沿用知识库默认。"""
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return normalize_separators([str(item) for item in data])
    except Exception:  # noqa: BLE001 - 非 JSON 按逗号分隔处理
        pass
    return normalize_separators(raw.split(","))


def _resolve_chunk_settings(
    kb: KnowledgeBase,
    chunk_size: int | None,
    chunk_overlap: int | None,
    chunk_strategy: str,
    separators: str,
    parser_engine: str,
    filename: str = "",
) -> tuple[int, int, str, list[str], str]:
    """合并上传参数与知识库默认值，并做边界校验。

    解析引擎优先级：请求显式指定 > 知识库按文件类型配置的规则 > 内置解析引擎。
    """
    size = int(chunk_size if chunk_size is not None else (kb.chunk_size or DEFAULT_CHUNK_SIZE))
    if not 100 <= size <= 4000:
        raise HTTPException(status_code=400, detail="分块大小需在 100 ~ 4000 字之间")
    overlap = int(
        chunk_overlap if chunk_overlap is not None else (kb.chunk_overlap or DEFAULT_CHUNK_OVERLAP)
    )
    if overlap < 0 or overlap >= size:
        raise HTTPException(status_code=400, detail="分块重叠需大于等于 0 且小于分块大小")
    strategy = (chunk_strategy or kb.chunk_strategy or DEFAULT_CHUNK_STRATEGY).strip().lower()
    if strategy not in CHUNK_STRATEGY_VALUES:
        raise HTTPException(status_code=400, detail=f"不支持的分块策略：{strategy}")
    requested = (parser_engine or "").strip().lower()
    if requested and requested not in PARSER_ENGINE_VALUES:
        raise HTTPException(status_code=400, detail=f"不支持的解析引擎：{requested}")
    try:
        engine = resolve_parser_engine(filename, kb.parser_engine_rules, requested)
    except UnsupportedDocument as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    sep_list = _parse_separators(separators)
    if sep_list is None:
        sep_list = normalize_separators(kb.separators or [])
    return size, overlap, strategy, sep_list, engine


@router.get("/meta", response_model=OwnKnowledgeMetaOut)
def read_meta(db: Session = Depends(get_db)) -> OwnKnowledgeMetaOut:
    """支持的文档格式、知识库类型、解析引擎、分块策略、嵌入模型与向量库状态。"""
    vector = weaviate_store.status()
    models = [
        OwnKnowledgeEmbeddingModelOut(**item) for item in embedding.list_embedding_models(db)
    ]
    return OwnKnowledgeMetaOut(
        extensions=sorted(SUPPORTED_EXTENSIONS),
        image_extensions=sorted(IMAGE_EXTENSIONS),
        max_size_mb=MAX_UPLOAD_BYTES // (1024 * 1024),
        max_images=MAX_IMAGES_PER_DOC,
        chunk_size=DEFAULT_CHUNK_SIZE,
        chunk_overlap=DEFAULT_CHUNK_OVERLAP,
        chunk_strategy=DEFAULT_CHUNK_STRATEGY,
        separators=DEFAULT_SEPARATORS,
        parser_engine=DEFAULT_PARSER_ENGINE,
        parser_engine_default=DEFAULT_PARSER_ENGINE,
        kb_types=[OwnKnowledgeKbTypeOut(**item) for item in KB_TYPES],
        chunk_strategies=[OwnKnowledgeOptionOut(**item) for item in CHUNK_STRATEGIES],
        parser_engines=[OwnKnowledgeOptionOut(**item) for item in PARSER_ENGINES],
        embedding_models=models,
        vision_models=[
            OwnKnowledgeVisionModelOut(**item) for item in vlm_service.list_vision_models(db)
        ],
        vector=OwnKnowledgeVectorOut(**vector),
    )


@router.get("/embedding-models", response_model=list[OwnKnowledgeEmbeddingModelOut])
def list_embedding_models(db: Session = Depends(get_db)) -> list[OwnKnowledgeEmbeddingModelOut]:
    """可选的嵌入模型（模型名含 embedding / bge / gte 等关键字）。"""
    return [
        OwnKnowledgeEmbeddingModelOut(**item) for item in embedding.list_embedding_models(db)
    ]


@router.get("", response_model=OwnKnowledgeBaseListOut)
def list_knowledge_bases(
    username: str = Depends(require_auth), db: Session = Depends(get_db)
) -> OwnKnowledgeBaseListOut:
    rows = db.query(KnowledgeBase).order_by(KnowledgeBase.created_at.desc()).all()
    all_granted, ids = _kb_scope(db, username, write=False)
    if not all_granted:
        rows = [row for row in rows if row.id in ids]
    stats = _stats(db, [row.id for row in rows])
    items = [_kb_out(row, stats.get(row.id)) for row in rows]
    return OwnKnowledgeBaseListOut(knowledge_bases=items, total=len(items))


@router.post("", response_model=OwnKnowledgeBaseOut)
def create_knowledge_base(
    body: OwnKnowledgeBaseIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> OwnKnowledgeBaseOut:
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="知识库名称不能为空")
    if db.query(KnowledgeBase).filter(KnowledgeBase.name == name).count():
        raise HTTPException(status_code=400, detail="同名知识库已存在")
    embedding_model_id, embedding_model = _resolve_embedding(db, body.embedding_model_id)
    enable_multimodal, vlm_model_id, vlm_model = _resolve_vlm(
        db, body.enable_multimodal, body.vlm_model_id
    )
    kb = KnowledgeBase(
        name=name,
        description=body.description.strip(),
        enabled=body.enabled,
        kb_type=body.kb_type,
        embedding_model_id=embedding_model_id,
        embedding_model=embedding_model,
        chunk_size=body.chunk_size,
        chunk_overlap=body.chunk_overlap,
        chunk_strategy=body.chunk_strategy,
        separators=normalize_separators(body.separators),
        parser_engine=normalize_parser_engine(body.parser_engine),
        parser_engine_rules=normalize_parser_rules(body.parser_engine_rules),
        enable_multimodal=enable_multimodal,
        vlm_model_id=vlm_model_id,
        vlm_model=vlm_model,
        created_by=username,
    )
    db.add(kb)
    db.commit()
    db.refresh(kb)
    return _kb_out(kb)


@router.put("/{kb_id}", response_model=OwnKnowledgeBaseOut)
def update_knowledge_base(
    kb_id: str,
    body: OwnKnowledgeBaseIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> OwnKnowledgeBaseOut:
    kb = _get_kb(db, kb_id)
    _assert_kb_access(db, username, kb_id, write=True)
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="知识库名称不能为空")
    duplicated = (
        db.query(KnowledgeBase)
        .filter(KnowledgeBase.name == name, KnowledgeBase.id != kb_id)
        .count()
    )
    if duplicated:
        raise HTTPException(status_code=400, detail="同名知识库已存在")
    stats = _stats(db, [kb.id]).get(kb.id, {})
    has_content = bool(
        stats.get("document_count") or stats.get("chunk_count") or stats.get("qa_count")
    )
    if body.kb_type != (kb.kb_type or "document") and has_content:
        raise HTTPException(
            status_code=400, detail="知识库已有内容，不能修改类型；请新建一个知识库"
        )
    embedding_model_id, embedding_model = _resolve_embedding(db, body.embedding_model_id)
    if embedding_model_id != (kb.embedding_model_id or "") and has_content:
        raise HTTPException(
            status_code=400, detail="知识库已有内容，不能更换嵌入模型；请新建知识库后重新入库"
        )
    if embedding_model_id != (kb.embedding_model_id or ""):
        # 旧向量维度可能不同，直接重建集合
        drop_kb_vectors(kb.id)
    enable_multimodal, vlm_model_id, vlm_model = _resolve_vlm(
        db, body.enable_multimodal, body.vlm_model_id
    )
    kb.name = name
    kb.description = body.description.strip()
    kb.enabled = body.enabled
    kb.kb_type = body.kb_type
    kb.embedding_model_id = embedding_model_id
    kb.embedding_model = embedding_model
    kb.enable_multimodal = enable_multimodal
    kb.vlm_model_id = vlm_model_id
    kb.vlm_model = vlm_model
    kb.chunk_size = body.chunk_size
    kb.chunk_overlap = body.chunk_overlap
    kb.chunk_strategy = body.chunk_strategy
    kb.separators = normalize_separators(body.separators)
    kb.parser_engine = normalize_parser_engine(body.parser_engine)
    kb.parser_engine_rules = normalize_parser_rules(body.parser_engine_rules)
    db.commit()
    db.refresh(kb)
    return _kb_out(kb, _stats(db, [kb.id]).get(kb.id))


@router.delete("/{kb_id}")
def delete_knowledge_base(
    kb_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    kb = _get_kb(db, kb_id)
    _assert_kb_access(db, username, kb_id, write=True)
    db.query(KnowledgeChunk).filter(KnowledgeChunk.kb_id == kb_id).delete(synchronize_session=False)
    db.query(KnowledgeDocument).filter(KnowledgeDocument.kb_id == kb_id).delete(synchronize_session=False)
    db.query(KnowledgeQaPair).filter(KnowledgeQaPair.kb_id == kb_id).delete(synchronize_session=False)
    db.delete(kb)
    db.commit()
    drop_kb_vectors(kb_id)
    return {"ok": True, "deleted": kb_id}


@router.get("/{kb_id}/documents", response_model=OwnKnowledgeDocumentListOut)
def list_documents(
    kb_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> OwnKnowledgeDocumentListOut:
    _get_kb(db, kb_id)
    _assert_kb_access(db, username, kb_id)
    rows = (
        db.query(KnowledgeDocument)
        .filter(KnowledgeDocument.kb_id == kb_id)
        .order_by(KnowledgeDocument.created_at.desc())
        .all()
    )
    return OwnKnowledgeDocumentListOut(
        documents=[OwnKnowledgeDocumentOut.model_validate(row, from_attributes=True) for row in rows],
        total=len(rows),
    )


@router.post("/{kb_id}/documents", response_model=OwnKnowledgeDocumentOut)
async def upload_document(
    kb_id: str,
    file: UploadFile = File(...),
    title: str = Form(""),
    chunk_size: int | None = Form(None),
    chunk_overlap: int | None = Form(None),
    chunk_strategy: str = Form(""),
    separators: str = Form(""),
    parser_engine: str = Form(""),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> OwnKnowledgeDocumentOut:
    """上传文档：按解析引擎抽取文本 → 按分块设置切片入库 → 写入向量库。"""
    kb = _get_kb(db, kb_id)
    _assert_kb_access(db, username, kb_id, write=True)
    if (kb.kb_type or "document") == "qa":
        raise HTTPException(
            status_code=400, detail="问答类型知识库不支持上传文档，请通过「问答管理」添加问答对"
        )
    size, overlap, strategy, sep_list, engine = _resolve_chunk_settings(
        kb, chunk_size, chunk_overlap, chunk_strategy, separators, parser_engine,
        filename=file.filename or "",
    )
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="文件内容为空")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件超过 10MB，请拆分后上传")
    filename = file.filename or "document.txt"
    image_only = is_image_file(filename)
    images: list[tuple[bytes, str]] = []
    text = ""
    if image_only:
        if not kb.enable_multimodal:
            raise HTTPException(
                status_code=400,
                detail="当前知识库未开启多模态图像处理，不能直接上传图片；请先在知识库设置中开启并选择视觉模型",
            )
        if not kb.vlm_model_id:
            raise HTTPException(
                status_code=400, detail="知识库未配置视觉模型，请在知识库设置中选择 VLM 视觉模型"
            )
        images = extract_images(filename, data)
        if not images:
            raise HTTPException(status_code=400, detail="图片为空或体积过小，无法解析")
    else:
        try:
            text = extract_text(filename, data, engine=engine)
        except UnsupportedDocument as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        # 开启多模态后，抽取文档内嵌图片交给视觉模型生成描述
        if kb.enable_multimodal and kb.vlm_model_id:
            images = extract_images(filename, data)

    captions: list[str] = []
    caption_errors: list[str] = []
    if images:
        captions, caption_errors = await _caption_images(db, kb, images)
        if image_only and not captions:
            reason = "；".join(caption_errors) or "视觉模型未返回描述"
            raise HTTPException(status_code=400, detail=f"图片解析失败：{reason}")
        if captions:
            caption_text = "\n\n".join(
                f"[图片 {index} 描述] {caption}" for index, caption in enumerate(captions, start=1)
            )
            text = f"{text}\n\n{caption_text}".strip() if text else caption_text

    pieces = split_text(
        text, chunk_size=size, overlap=overlap, separators=sep_list, strategy=strategy
    )
    if not pieces:
        raise HTTPException(status_code=400, detail="文档解析后没有可用内容")
    doc = KnowledgeDocument(
        kb_id=kb_id,
        title=(title or filename.rsplit(".", 1)[0]).strip()[:256],
        filename=filename[:256],
        content_type=(file.content_type or "application/octet-stream")[:64],
        size_bytes=len(data),
        char_count=len(text),
        chunk_count=len(pieces),
        image_count=len(captions),
        status="ready",
        error="；".join(caption_errors)[:512],
        chunk_size=size,
        chunk_overlap=overlap,
        chunk_strategy=strategy,
        separators=sep_list,
        parser_engine=engine,
        created_by=username,
    )
    db.add(doc)
    db.flush()
    # 保留原文（doc.id 在 flush 后生成），供消息里点击来源时按原格式在线预览
    _save_kb_file(doc, data)
    for ordinal, piece in enumerate(pieces, start=1):
        db.add(KnowledgeChunk(kb_id=kb_id, doc_id=doc.id, ordinal=ordinal, content=piece))
    kb.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(doc)

    chunks = (
        db.query(KnowledgeChunk)
        .filter(KnowledgeChunk.doc_id == doc.id)
        .order_by(KnowledgeChunk.ordinal.asc())
        .all()
    )
    vector_status, vector_error = index_document(db, kb, doc, chunks)
    doc.vector_status = vector_status
    doc.vector_error = vector_error
    db.commit()
    db.refresh(doc)
    return OwnKnowledgeDocumentOut.model_validate(doc, from_attributes=True)


@router.post("/{kb_id}/webpages", response_model=OwnKnowledgeDocumentOut)
async def import_webpage(
    kb_id: str,
    body: OwnKnowledgeWebpageIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> OwnKnowledgeDocumentOut:
    """导入网页：抓取页面 → 提取正文 → 按分块设置切片入库 → 写入向量库。

    参考 WeKnora 的网页知识导入；分块参数留空时沿用知识库默认值。
    """
    kb = _get_kb(db, kb_id)
    _assert_kb_access(db, username, kb_id, write=True)
    if (kb.kb_type or "document") == "qa":
        raise HTTPException(
            status_code=400, detail="问答类型知识库不支持导入网页，请通过「问答管理」添加问答对"
        )
    size, overlap, strategy, sep_list, engine = _resolve_chunk_settings(
        kb, body.chunk_size, body.chunk_overlap, body.chunk_strategy, "", body.parser_engine,
        filename=body.url,
    )
    if body.separators:
        sep_list = normalize_separators(body.separators)
    try:
        final_url, raw_html, page_bytes = await fetch_webpage(body.url)
        page_title, text = parse_webpage(raw_html)
    except UnsupportedDocument as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    pieces = split_text(
        text, chunk_size=size, overlap=overlap, separators=sep_list, strategy=strategy
    )
    if not pieces:
        raise HTTPException(status_code=400, detail="网页解析后没有可用内容")
    doc = KnowledgeDocument(
        kb_id=kb_id,
        title=(body.title or page_title or final_url).strip()[:256],
        filename=final_url[:256],
        content_type="text/html",
        size_bytes=page_bytes,
        char_count=len(text),
        chunk_count=len(pieces),
        status="ready",
        chunk_size=size,
        chunk_overlap=overlap,
        chunk_strategy=strategy,
        separators=sep_list,
        parser_engine=engine,
        created_by=username,
    )
    db.add(doc)
    db.flush()
    for ordinal, piece in enumerate(pieces, start=1):
        db.add(KnowledgeChunk(kb_id=kb_id, doc_id=doc.id, ordinal=ordinal, content=piece))
    kb.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(doc)

    chunks = (
        db.query(KnowledgeChunk)
        .filter(KnowledgeChunk.doc_id == doc.id)
        .order_by(KnowledgeChunk.ordinal.asc())
        .all()
    )
    vector_status, vector_error = index_document(db, kb, doc, chunks)
    doc.vector_status = vector_status
    doc.vector_error = vector_error
    db.commit()
    db.refresh(doc)
    return OwnKnowledgeDocumentOut.model_validate(doc, from_attributes=True)


@router.delete("/documents/{doc_id}")
def delete_document(
    doc_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    doc = db.get(KnowledgeDocument, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    _assert_kb_access(db, username, doc.kb_id, write=True)
    db.query(KnowledgeChunk).filter(KnowledgeChunk.doc_id == doc_id).delete(synchronize_session=False)
    db.delete(doc)
    db.commit()
    delete_document_vectors(doc.kb_id, doc_id)
    _delete_kb_file(doc_id)
    return {"ok": True, "deleted": doc_id}


def _get_kb_document(db: Session, doc_id: str, username: str, *, write: bool = False) -> KnowledgeDocument:
    doc = db.get(KnowledgeDocument, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    _assert_kb_access(db, username, doc.kb_id, write=write)
    return doc


@router.get("/documents/{doc_id}/preview")
def preview_document(
    doc_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """知识库文档原格式预览：复用工作区预览能力（docx→HTML / pdf 元数据 / 文本等）。

    历史入库文档未保留原文（或原文清理失败）时返回 404，前端退回展示命中切片。
    """
    doc = _get_kb_document(db, doc_id, username)
    path = _kb_file_path(doc)
    if not path.exists():
        raise HTTPException(status_code=404, detail="该文档未保留原始文件，无法按原格式预览")
    try:
        data = build_preview(path)
    except Exception:  # noqa: BLE001 - 解析失败不影响主流程，前端退回切片预览
        logger.exception("知识库文档 %s 原文解析失败", doc_id)
        raise HTTPException(status_code=500, detail="文档解析失败，无法预览") from None
    data["doc_id"] = doc.id
    data["filename"] = doc.filename or doc.title or path.name
    return data


@router.get("/documents/{doc_id}/file")
def download_document_file(
    doc_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> FileResponse:
    """知识库文档原文：前端转 blob 供 PDF 内嵌预览，也可触发浏览器下载。"""
    doc = _get_kb_document(db, doc_id, username)
    path = _kb_file_path(doc)
    if not path.exists():
        raise HTTPException(status_code=404, detail="该文档未保留原始文件")
    media = _FILE_MIMES.get(path.suffix) or doc.content_type or "application/octet-stream"
    return FileResponse(path, media_type=media, filename=doc.filename or path.name)


@router.get("/preview/resolve")
def resolve_kb_document(
    dataset: str = Query(min_length=1, max_length=256),
    filename: str = Query(min_length=1, max_length=256),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """按知识库名 + 文档名反查 doc_id：兼容 kb_sources 块未带 doc_id 的历史消息。"""
    name = dataset.strip()
    if name.startswith("[自有] "):
        name = name[len("[自有] ") :].strip()
    kb = db.query(KnowledgeBase).filter(KnowledgeBase.name == name).first()
    if kb is None:
        raise HTTPException(status_code=404, detail="未找到对应知识库")
    _assert_kb_access(db, username, kb.id)
    doc = (
        db.query(KnowledgeDocument)
        .filter(
            KnowledgeDocument.kb_id == kb.id,
            (KnowledgeDocument.title == filename) | (KnowledgeDocument.filename == filename),
        )
        .first()
    )
    if doc is None:
        raise HTTPException(status_code=404, detail="未找到对应文档")
    return {"doc_id": doc.id, "kb_id": kb.id}


@router.post("/documents/{doc_id}/reparse", response_model=OwnKnowledgeDocumentOut)
async def reparse_document(
    doc_id: str,
    body: OwnKnowledgeReparseIn,
    background_tasks: BackgroundTasks,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> OwnKnowledgeDocumentOut:
    """重建知识（参考 WeKnora）：清空旧切片，按新配置重新解析原文并重建向量索引。

    - 接口只做校验并把文档置为「解析中」，解析在后台任务执行（大文档不阻塞请求）；
    - 普通文档：读取上次上传保留的原文重新抽取文本；
    - 网页导入的文档：重新抓取页面正文；
    - 分块与解析参数留空时沿用知识库默认值。
    """
    doc = _get_kb_document(db, doc_id, username, write=True)
    if doc.status == "parsing":
        raise HTTPException(status_code=409, detail="该文档正在解析中，请等待完成后再试")
    kb = _get_kb(db, doc.kb_id)
    size, overlap, strategy, sep_list, engine = _resolve_chunk_settings(
        kb, body.chunk_size, body.chunk_overlap, body.chunk_strategy, "", body.parser_engine,
        filename=doc.filename or "",
    )
    if body.separators:
        sep_list = normalize_separators(body.separators)

    # 网页之外的文档先确认原文可用（图片/无原文直接拒绝，避免进入「解析中」后才发现）
    is_webpage = doc.content_type == "text/html" or (doc.filename or "").startswith("http")
    if not is_webpage:
        if is_image_file(doc.filename):
            raise HTTPException(status_code=400, detail="图片文档不支持重建知识，请删除后重新上传")
        if not _kb_file_path(doc).exists():
            raise HTTPException(
                status_code=400,
                detail="该文档未保留原始文件（历史入库文档），无法重建知识；请删除后重新上传",
            )

    # 置为「解析中」后立即返回；失败时后台任务会把状态置为 failed 并保留原切片
    doc.status = "parsing"
    doc.error = ""
    doc.vector_status = ""
    doc.vector_error = ""
    db.commit()
    db.refresh(doc)

    background_tasks.add_task(
        _run_reparse_background,
        doc_id=doc.id,
        kb_id=kb.id,
        size=size,
        overlap=overlap,
        strategy=strategy,
        sep_list=list(sep_list),
        engine=engine,
    )
    return OwnKnowledgeDocumentOut.model_validate(doc, from_attributes=True)


async def _run_reparse_background(
    *,
    doc_id: str,
    kb_id: str,
    size: int,
    overlap: int,
    strategy: str,
    sep_list: list[str],
    engine: str,
) -> None:
    """后台执行重建：重新解析原文 → 重建切片 → 重建向量索引。

    使用独立数据库会话（请求会话已关闭）；任何失败都把状态置为 failed，
    原切片保留不动，便于用户重试。
    """
    db = SessionLocal()
    try:
        doc = db.get(KnowledgeDocument, doc_id)
        kb = db.get(KnowledgeBase, kb_id)
        if doc is None or kb is None:  # 解析期间被删除
            return
        try:
            if doc.content_type == "text/html" or (doc.filename or "").startswith("http"):
                _final_url, _raw_html, _page_bytes = await fetch_webpage(doc.filename)
                text = parse_webpage(_raw_html)[1]
            else:
                data = _kb_file_path(doc).read_bytes()
                text = extract_text(doc.filename, data, engine=engine)
                # 开启多模态后随重建重新生成图片描述（与上传流程一致）
                if kb.enable_multimodal and kb.vlm_model_id:
                    images = extract_images(doc.filename, data)
                    captions, caption_errors = await _caption_images(db, kb, images)
                    if captions:
                        caption_text = "\n\n".join(
                            f"[图片 {index} 描述] {caption}"
                            for index, caption in enumerate(captions, start=1)
                        )
                        text = f"{text}\n\n{caption_text}".strip() if text else caption_text
                    doc.error = "；".join(caption_errors)[:512]
                    doc.image_count = len(captions)

            pieces = split_text(
                text, chunk_size=size, overlap=overlap, separators=sep_list, strategy=strategy
            )
            if not pieces:
                raise ValueError("重新解析后没有可用内容，已保留原切片")

            # 清空旧切片与旧向量，写入新切片并重建向量索引
            db.query(KnowledgeChunk).filter(KnowledgeChunk.doc_id == doc_id).delete(
                synchronize_session=False
            )
            db.commit()
            delete_document_vectors(kb.id, doc_id)
            for ordinal, piece in enumerate(pieces, start=1):
                db.add(KnowledgeChunk(kb_id=kb.id, doc_id=doc.id, ordinal=ordinal, content=piece))
            doc.char_count = len(text)
            doc.chunk_count = len(pieces)
            doc.chunk_size = size
            doc.chunk_overlap = overlap
            doc.chunk_strategy = strategy
            doc.separators = sep_list
            doc.parser_engine = engine
            doc.status = "ready"
            kb.updated_at = datetime.now(timezone.utc)
            db.commit()

            chunks = (
                db.query(KnowledgeChunk)
                .filter(KnowledgeChunk.doc_id == doc.id)
                .order_by(KnowledgeChunk.ordinal.asc())
                .all()
            )
            vector_status, vector_error = index_document(db, kb, doc, chunks)
            doc.vector_status = vector_status
            doc.vector_error = vector_error
            db.commit()
        except Exception as exc:  # noqa: BLE001 - 失败落状态，保留原切片供重试
            db.rollback()
            doc = db.get(KnowledgeDocument, doc_id)
            if doc is not None:
                doc.status = "failed"
                doc.error = str(exc)[:512]
                db.commit()
            logger.exception("知识库文档 %s 重建失败", doc_id)
    finally:
        db.close()


@router.get("/documents/{doc_id}/chunks", response_model=OwnKnowledgeChunkListOut)
def list_chunks(
    doc_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> OwnKnowledgeChunkListOut:
    doc = db.get(KnowledgeDocument, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    _assert_kb_access(db, username, doc.kb_id)
    rows = (
        db.query(KnowledgeChunk)
        .filter(KnowledgeChunk.doc_id == doc_id)
        .order_by(KnowledgeChunk.ordinal.asc())
        .limit(limit)
        .all()
    )
    return OwnKnowledgeChunkListOut(
        doc_id=doc_id,
        chunks=[OwnKnowledgeChunkOut.model_validate(row, from_attributes=True) for row in rows],
        total=len(rows),
    )


# ---------- 问答类型知识库 ----------
def _get_qa_kb(db: Session, kb_id: str) -> KnowledgeBase:
    kb = _get_kb(db, kb_id)
    if (kb.kb_type or "document") != "qa":
        raise HTTPException(status_code=400, detail="该知识库为文档类型，请使用文档管理")
    return kb


@router.get("/{kb_id}/qa-pairs", response_model=OwnKnowledgeQaListOut)
def list_qa_pairs(
    kb_id: str,
    limit: int = Query(default=500, ge=1, le=2000),
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> OwnKnowledgeQaListOut:
    _get_qa_kb(db, kb_id)
    _assert_kb_access(db, username, kb_id)
    rows = (
        db.query(KnowledgeQaPair)
        .filter(KnowledgeQaPair.kb_id == kb_id)
        .order_by(KnowledgeQaPair.created_at.desc())
        .limit(limit)
        .all()
    )
    return OwnKnowledgeQaListOut(
        qa_pairs=[OwnKnowledgeQaOut.model_validate(row, from_attributes=True) for row in rows],
        total=len(rows),
    )


@router.post("/{kb_id}/qa-pairs", response_model=OwnKnowledgeQaOut)
def create_qa_pair(
    kb_id: str,
    body: OwnKnowledgeQaIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> OwnKnowledgeQaOut:
    kb = _get_qa_kb(db, kb_id)
    _assert_kb_access(db, username, kb_id, write=True)
    pair = KnowledgeQaPair(
        kb_id=kb_id,
        question=body.question.strip(),
        answer=body.answer.strip(),
        created_by=username,
    )
    db.add(pair)
    kb.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(pair)
    index_qa_pair(db, kb, pair)
    return OwnKnowledgeQaOut.model_validate(pair, from_attributes=True)


@router.put("/qa-pairs/{pair_id}", response_model=OwnKnowledgeQaOut)
def update_qa_pair(
    pair_id: str,
    body: OwnKnowledgeQaIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> OwnKnowledgeQaOut:
    pair = db.get(KnowledgeQaPair, pair_id)
    if pair is None:
        raise HTTPException(status_code=404, detail="问答对不存在")
    kb = _get_kb(db, pair.kb_id)
    _assert_kb_access(db, username, pair.kb_id, write=True)
    pair.question = body.question.strip()
    pair.answer = body.answer.strip()
    pair.updated_at = datetime.now(timezone.utc)
    kb.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(pair)
    index_qa_pair(db, kb, pair)
    return OwnKnowledgeQaOut.model_validate(pair, from_attributes=True)


@router.delete("/qa-pairs/{pair_id}")
def delete_qa_pair(
    pair_id: str,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    pair = db.get(KnowledgeQaPair, pair_id)
    if pair is None:
        raise HTTPException(status_code=404, detail="问答对不存在")
    _assert_kb_access(db, username, pair.kb_id, write=True)
    kb_id = pair.kb_id
    db.delete(pair)
    db.commit()
    delete_qa_vector(kb_id, pair_id)
    return {"ok": True, "deleted": pair_id}


@router.post("/search", response_model=OwnKnowledgeSearchOut)
def search_knowledge_bases(
    body: OwnKnowledgeSearchIn,
    username: str = Depends(require_auth),
    db: Session = Depends(get_db),
) -> OwnKnowledgeSearchOut:
    """检索自有知识库：优先向量检索，失败自动退回关键词检索。"""
    started = time.perf_counter()
    # 未传 kb_ids 表示检索全部启用的知识库；结果始终裁剪到当前用户的授权范围
    candidates: list[str] | None = None
    if body.kb_ids:
        existing = {
            row.id
            for row in db.query(KnowledgeBase.id).filter(KnowledgeBase.id.in_(body.kb_ids)).all()
        }
        candidates = [kb_id for kb_id in body.kb_ids if kb_id in existing]
    all_granted, allowed_ids = _kb_scope(db, username, write=False)
    if not all_granted:
        candidates = (
            list(allowed_ids) if candidates is None else [i for i in candidates if i in allowed_ids]
        )
    result = search(db, body.question, kb_ids=candidates, top_k=body.top_k)
    return OwnKnowledgeSearchOut(
        question=result["question"],
        hits=result["hits"],
        scanned=result["scanned"],
        elapsed_ms=int((time.perf_counter() - started) * 1000),
        mode=result.get("mode", "keyword"),
        knowledge_bases=result["knowledge_bases"],
    )

