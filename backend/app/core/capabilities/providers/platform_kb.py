"""知识库能力：预设绑定范围、检索与知识库/文档查询。"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from ..registry import capability
from ._platform_shared import (
    EMPTY_PARAMS,
    PLUGIN_KB,
    SessionLocal,
    _iso,
    _limit,
    _params,
    _set_int,
)

# 本次运行绑定的知识库（由 Preset 配置注入）：None 表示该预设未绑定，禁止检索
_KB_SCOPE: ContextVar[dict[str, str] | None] = ContextVar("kb_scope", default=None)


@contextmanager
def kb_scope(dataset_id: str | None, dataset_name: str | None = None):
    """在运行期间限定 kb_search 只能检索预设绑定的知识库。"""
    token = _KB_SCOPE.set(
        {"dataset_id": dataset_id, "dataset_name": dataset_name or ""} if dataset_id else None
    )
    try:
        yield
    finally:
        _KB_SCOPE.reset(token)


def _kb_config(db: Any) -> Any:
    from ....models import KnowledgeBaseConfig

    return db.get(KnowledgeBaseConfig, "default")


@capability(
    "kb_status",
    kind="platform",
    title="知识库状态",
    plugin_key=PLUGIN_KB,
    metadata={
        "description": "读取知识库对接状态：是否启用、类型、知识库名称与检索参数（脱敏）",
        "parameters": EMPTY_PARAMS,
    },
)
def kb_status(_args: dict[str, Any]) -> dict[str, Any]:
    """知识库对接状态（脱敏）：是否启用、类型、知识库与检索参数。"""
    from ...knowledge_base import config_brief

    scope = _KB_SCOPE.get()
    if scope and str(scope["dataset_id"]).startswith("own:"):
        scope_name = scope["dataset_name"] or scope["dataset_id"][4:]
        return {
            "enabled": True,
            "configured": True,
            "mode": "own",
            "provider_label": "平台自有知识库",
            "bound_dataset_id": scope["dataset_id"],
            "bound_dataset_name": scope_name,
            "hint": f"当前预设已绑定平台自有知识库「{scope_name}」，kb_search 在本地切片中检索",
        }
    if scope and str(scope["dataset_id"]).startswith("tp:"):
        from ....models import ThirdPartyKnowledgeBase

        tp_id = scope["dataset_id"][3:]
        with SessionLocal() as db:
            row = db.get(ThirdPartyKnowledgeBase, tp_id)
        if row is None:
            return {
                "enabled": False,
                "configured": False,
                "mode": "third_party",
                "bound_dataset_id": scope["dataset_id"],
                "bound_dataset_name": scope["dataset_name"],
                "hint": "预设绑定的第三方知识库已被删除，请在 Agent 预设中重新绑定",
            }
        scope_name = scope["dataset_name"] or row.name or row.dataset_name
        configured = bool(row.base_url and row.api_key and row.dataset_id)
        return {
            "enabled": row.enabled,
            "configured": configured,
            "mode": "third_party",
            "provider_label": row.provider or "第三方知识库",
            "bound_dataset_id": scope["dataset_id"],
            "bound_dataset_name": scope_name,
            "dataset_id": row.dataset_id,
            "dataset_name": row.dataset_name,
            "top_k": row.top_k,
            "hint": (
                f"当前预设已绑定第三方知识库「{scope_name}」，kb_search 仅在该库内检索"
                if row.enabled and configured
                else "预设绑定的第三方知识库已停用或配置不完整，请检查知识库卡片"
            ),
        }
    with SessionLocal() as db:
        cfg = _kb_config(db)
        if cfg is None:
            return {
                "enabled": False,
                "configured": False,
                "bound_dataset_id": scope["dataset_id"] if scope else None,
                "bound_dataset_name": scope["dataset_name"] if scope else None,
                "hint": "尚未配置知识库，请先在设置 → 能力集成 → 知识库对接中完成配置",
            }
        data = config_brief(cfg)
        if scope:
            data["bound_dataset_id"] = scope["dataset_id"]
            data["bound_dataset_name"] = scope["dataset_name"]
        if not data["enabled"]:
            data["hint"] = "知识库当前未启用，请在设置 → 能力集成 → 知识库对接中开启"
        elif not data["configured"]:
            data["hint"] = "知识库配置不完整（缺少服务地址、API Key 或知识库），请检查设置"
        elif scope:
            scope_name = scope["dataset_name"] or scope["dataset_id"]
            data["hint"] = f"当前预设已绑定知识库「{scope_name}」，kb_search 仅在该库内检索"
        else:
            data["hint"] = "当前预设未绑定知识库，kb_search 不可用；请在 Agent 预设中绑定"
        return data


@capability(
    "kb_search",
    kind="platform",
    title="知识库检索",
    plugin_key=PLUGIN_KB,
    metadata={
        "description": (
            "在预设绑定的知识库中检索（平台自有知识库 / RAGFlow / Dify / WeKnora），"
            "返回相关片段、相似度、来源知识库（dataset）与来源文档（source）；"
            "每个片段带 citation「知识库：X｜文档：Y」，回答时必须原样标注引用来源"
        ),
        "parameters": _params(
            {
                "question": {"type": "string", "description": "检索问题，建议使用完整自然语言描述"},
                "top_k": {"type": "integer", "description": "返回片段数，1-20，默认 5"},
            },
            ["question"],
        ),
    },
)
def kb_search(args: dict[str, Any]) -> list[dict[str, Any]]:
    """在预设绑定的知识库里检索，返回命中的片段与相似度。

    预设绑定的数据集 id 以 ``own:`` 开头时检索平台自有知识库，
    否则走第三方 RAG 服务，两者对模型暴露相同的返回结构。
    """
    from ...knowledge_base import search

    scope = _KB_SCOPE.get()
    if not scope:
        raise ValueError(
            "当前预设未绑定知识库，无法检索。"
            "请在「Agent 预设」编辑页为该预设绑定知识库后再试"
        )
    question = str(args.get("question") or "").strip()
    if not question:
        raise ValueError("kb_search 需要 question 参数")
    top_k = _set_int(args, "top_k", 5, 1, 20)
    dataset_id = scope["dataset_id"]
    if dataset_id.startswith("own:"):
        return _own_kb_search(dataset_id[4:], question, top_k, scope["dataset_name"])
    if dataset_id.startswith("tp:"):
        hits = _third_party_kb_search(dataset_id[3:], question, top_k)
        return _decorate_hits(hits, scope["dataset_name"])
    with SessionLocal() as db:
        cfg = _kb_config(db)
        if cfg is None or not cfg.enabled:
            raise ValueError("知识库未启用，请先在设置 → 能力集成 → 知识库中完成配置并开启")
        # 用预设绑定的数据集覆盖全局选择，实现「预设只能使用自己绑定的知识库」
        scoped_cfg = {
            "provider": cfg.provider,
            "base_url": cfg.base_url,
            "api_key": cfg.api_key,
            "dataset_id": scope["dataset_id"],
            "dataset_name": scope["dataset_name"],
            "top_k": cfg.top_k,
            "score_threshold": cfg.score_threshold,
            "timeout_s": cfg.timeout_s,
        }
        hits = search(scoped_cfg, question, top_k=top_k)
    return _decorate_hits(hits, scope["dataset_name"] or scope["dataset_id"])


def _third_party_kb_search(tp_id: str, question: str, top_k: int) -> list[dict[str, Any]]:
    """检索预设绑定的第三方知识库连接（tp:<id>）。"""
    from ....models import ThirdPartyKnowledgeBase
    from ...knowledge_base import search

    with SessionLocal() as db:
        row = db.get(ThirdPartyKnowledgeBase, tp_id)
        if row is None:
            raise ValueError(
                "预设绑定的第三方知识库已被删除，请在「Agent 预设」中重新绑定知识库"
            )
        if not row.enabled:
            raise ValueError("预设绑定的第三方知识库已停用，请先在知识库页面启用")
        cfg = {
            "provider": row.provider,
            "base_url": row.base_url,
            "api_key": row.api_key,
            "dataset_id": row.dataset_id,
            "dataset_name": row.dataset_name,
            "top_k": row.top_k,
            "score_threshold": row.score_threshold,
            "timeout_s": row.timeout_s,
        }
        return search(cfg, question, top_k=top_k)


def _decorate_hits(hits: list[dict[str, Any]], scope_name: str | None) -> list[dict[str, Any]]:
    """给命中片段补全来源标注，并把来源前置到正文供模型引用。"""
    name = (scope_name or "").strip()
    for hit in hits:
        source = str(hit.get("source") or "").strip()
        dataset = str(hit.get("dataset") or name or "").strip()
        citation = str(hit.get("citation") or "").strip() or (
            f"知识库：{dataset}｜文档：{source or '未命名文档'}"
        )
        hit["source"] = source
        hit["dataset"] = dataset
        hit["citation"] = citation
        # 来源标记前置到片段正文，确保模型回答时能带上「哪个知识库的哪份文档」
        hit["content"] = f"【{citation}】\n{str(hit.get('content') or '')[:1500]}"
    return hits


def _own_kb_search(kb_id: str, question: str, top_k: int, scope_name: str) -> list[dict[str, Any]]:
    """检索平台自有知识库，输出与第三方检索一致的字段结构。"""
    from ...own_kb import search as own_search

    with SessionLocal() as db:
        result = own_search(db, question, kb_ids=[kb_id], top_k=top_k)
    dataset = scope_name or kb_id
    return [
        {
            "content": (
                f"【知识库：{dataset}｜文档：{hit['doc_title'] or hit['filename']}】\n"
                f"{hit['content'][:1500]}"
            ),
            "score": hit["score"],
            "source": hit["doc_title"] or hit["filename"],
            "dataset": dataset,
            "citation": f"知识库：{dataset}｜文档：{hit['doc_title'] or hit['filename']}",
            # 随来源落库：前端点击来源标记时凭 doc_id 拉取原文做原格式预览
            "doc_id": str(hit.get("doc_id") or ""),
        }
        for hit in result["hits"]
    ]


@capability(
    "kb_list_datasets",
    kind="platform",
    title="知识库列表",
    plugin_key=PLUGIN_KB,
    metadata={
        "description": "列出当前知识库账号下可见的知识库/数据集",
        "parameters": EMPTY_PARAMS,
    },
)
def kb_list_datasets(_args: dict[str, Any]) -> list[dict[str, Any]]:
    """列出自有知识库与已保存的第三方知识库连接。"""
    from ....models import KnowledgeBase, ThirdPartyKnowledgeBase
    from ...knowledge_base import list_datasets

    with SessionLocal() as db:
        own = [
            {
                "id": f"own:{row.id}",
                "name": f"[自有] {row.name}",
                "description": row.description or "平台自有知识库（本地文档检索）",
            }
            for row in db.query(KnowledgeBase).filter(KnowledgeBase.enabled.is_(True)).all()
        ]
        third = [
            {
                "id": f"tp:{row.id}",
                "name": f"[第三方] {row.name or row.dataset_name or row.id}",
                "description": (
                    f"{row.provider} · {row.dataset_name or row.dataset_id}"
                    + (" · 已停用" if not row.enabled else "")
                ),
            }
            for row in db.query(ThirdPartyKnowledgeBase)
            .order_by(ThirdPartyKnowledgeBase.created_at)
            .all()
        ]
        cfg = _kb_config(db)
        if cfg is None:
            if own or third:
                return own + third
            raise ValueError("尚未配置知识库，请先在设置 → 能力集成 → 知识库中完成配置")
        try:
            # 历史单例配置仍可列出其远端数据集，保持向后兼容
            legacy = list_datasets(cfg)
        except Exception:  # noqa: BLE001 - 历史配置不可用时忽略，返回自有/第三方库
            legacy = []
        combined = own + third + legacy
        if not combined:
            raise ValueError("尚未配置知识库，请先在设置 → 能力集成 → 知识库中完成配置")
        return combined


@capability(
    "list_own_knowledge_bases",
    kind="platform",
    title="自有知识库统计",
    plugin_key=PLUGIN_KB,
    metadata={
        "description": "列出平台自有知识库及其文档数、切片数与启用状态",
        "parameters": EMPTY_PARAMS,
    },
)
def list_own_knowledge_bases(_args: dict[str, Any]) -> list[dict[str, Any]]:
    """平台自有知识库及其文档/切片统计。"""
    from sqlalchemy import func

    from ....models import KnowledgeBase, KnowledgeDocument

    with SessionLocal() as db:
        rows = db.query(KnowledgeBase).order_by(KnowledgeBase.created_at).all()
        doc_counts = dict(
            db.query(KnowledgeDocument.kb_id, func.count(KnowledgeDocument.id))
            .group_by(KnowledgeDocument.kb_id)
            .all()
        )
        chunk_counts = dict(
            db.query(KnowledgeDocument.kb_id, func.sum(KnowledgeDocument.chunk_count))
            .group_by(KnowledgeDocument.kb_id)
            .all()
        )
    return [
        {
            "id": row.id,
            "name": row.name,
            "description": row.description,
            "kb_type": row.kb_type,
            "enabled": row.enabled,
            "document_count": int(doc_counts.get(row.id) or 0),
            "chunk_count": int(chunk_counts.get(row.id) or 0),
            "embedding_model": row.embedding_model,
            "created_at": _iso(row.created_at),
        }
        for row in rows
    ]


@capability(
    "list_kb_documents",
    kind="platform",
    title="知识库文档列表",
    plugin_key=PLUGIN_KB,
    metadata={
        "description": "列出某个自有知识库下的文档（按 kb_id 或 kb_name 定位）",
        "parameters": _params(
            {
                "kb_id": {"type": "string", "description": "知识库 id"},
                "kb_name": {"type": "string", "description": "知识库名称（与 kb_id 二选一）"},
                "limit": {"type": "integer", "description": "返回条数，1-200，默认 50"},
            }
        ),
    },
)
def list_kb_documents(args: dict[str, Any]) -> dict[str, Any]:
    """列出自有知识库下的文档（按知识库 id 或名称）。"""
    from ....models import KnowledgeBase, KnowledgeDocument

    reference = str(args.get("kb_id") or args.get("kb_name") or "").strip()
    if not reference:
        raise ValueError("需要提供 kb_id 或 kb_name")
    limit = _limit(args, 50, 200)
    with SessionLocal() as db:
        kb = db.get(KnowledgeBase, reference)
        if kb is None:
            kb = db.query(KnowledgeBase).filter(KnowledgeBase.name == reference).first()
        if kb is None:
            raise ValueError(f"知识库不存在: {reference}")
        rows = (
            db.query(KnowledgeDocument)
            .filter(KnowledgeDocument.kb_id == kb.id)
            .order_by(KnowledgeDocument.created_at.desc())
            .limit(limit)
            .all()
        )
        return {
            "knowledge_base": {"id": kb.id, "name": kb.name, "kb_type": kb.kb_type},
            "documents": [
                {
                    "id": row.id,
                    "title": row.title,
                    "filename": row.filename,
                    "status": row.status,
                    "chunk_count": row.chunk_count,
                    "char_count": row.char_count,
                    "vector_status": row.vector_status,
                    "created_at": _iso(row.created_at),
                }
                for row in rows
            ],
        }
