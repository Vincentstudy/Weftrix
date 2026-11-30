"""知识库对接 API：配置读写、数据集拉取与连接测试。

配置为单例行（id=default）。api_key 只入库不回显，读取接口统一返回掩码；
前端再次保存时若传回掩码或留空，则保留原密钥不变。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..core.knowledge_base import (
    AUTO_PROVIDER,
    PROVIDERS,
    KnowledgeBaseError,
    mask_api_key,
    normalize_base_url,
    resolve_datasets,
    test_connection,
)
from ..core.run_manager import reset_kb_failure_cache
from ..database import get_db
from ..models import KnowledgeBaseConfig, Preset, ThirdPartyKnowledgeBase
from ..schemas import (
    KnowledgeBaseConfigIn,
    KnowledgeBaseConfigOut,
    KnowledgeBaseConnectionIn,
    KnowledgeBaseDatasetListOut,
    KnowledgeBaseProviderOut,
    KnowledgeBaseTestIn,
    KnowledgeBaseTestOut,
    ThirdPartyKbIn,
    ThirdPartyKbOut,
)

router = APIRouter(prefix="/api/knowledge-base", tags=["knowledge-base"])


def get_config(db: Session) -> KnowledgeBaseConfig:
    """读取单例配置，不存在时创建默认行。"""
    cfg = db.get(KnowledgeBaseConfig, "default")
    if cfg is None:
        cfg = KnowledgeBaseConfig(id="default")
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def _config_out(cfg: KnowledgeBaseConfig) -> KnowledgeBaseConfigOut:
    return KnowledgeBaseConfigOut(
        enabled=cfg.enabled,
        provider=cfg.provider,
        base_url=cfg.base_url,
        api_key=mask_api_key(cfg.api_key),
        has_api_key=bool(cfg.api_key),
        dataset_id=cfg.dataset_id,
        dataset_name=cfg.dataset_name,
        top_k=cfg.top_k,
        score_threshold=cfg.score_threshold,
        timeout_s=cfg.timeout_s,
        updated_at=cfg.updated_at,
    )


def _resolve_key(
    submitted: str, saved: KnowledgeBaseConfig | ThirdPartyKnowledgeBase
) -> str:
    """空值或掩码值都视为「沿用已保存的密钥」。"""
    value = (submitted or "").strip()
    if not value or "****" in value:
        return saved.api_key
    return value


def _provider_label(provider: str) -> str:
    if not provider or provider == AUTO_PROVIDER:
        return "自动识别"
    return (PROVIDERS.get(provider) or {}).get("label", provider)


def _connection(body: KnowledgeBaseConnectionIn, saved: KnowledgeBaseConfig) -> dict:
    """把表单参数与已保存密钥合成一次临时连接配置。"""
    return {
        "provider": body.provider,
        "base_url": normalize_base_url(body.base_url),
        "api_key": _resolve_key(body.api_key, saved),
        "timeout_s": body.timeout_s,
    }


@router.get("/config", response_model=KnowledgeBaseConfigOut)
def read_config(db: Session = Depends(get_db)) -> KnowledgeBaseConfigOut:
    return _config_out(get_config(db))


@router.put("/config", response_model=KnowledgeBaseConfigOut)
def update_config(body: KnowledgeBaseConfigIn, db: Session = Depends(get_db)) -> KnowledgeBaseConfigOut:
    """保存知识库配置；权限由全局 RBAC 中间件按路径校验。"""
    cfg = get_config(db)
    cfg.enabled = body.enabled
    cfg.provider = body.provider
    cfg.base_url = normalize_base_url(body.base_url)
    key = _resolve_key(body.api_key, cfg)
    cfg.api_key = key
    cfg.dataset_id = body.dataset_id.strip()
    cfg.dataset_name = body.dataset_name.strip()
    cfg.top_k = body.top_k
    cfg.score_threshold = body.score_threshold
    cfg.timeout_s = body.timeout_s
    db.commit()
    db.refresh(cfg)
    # 配置变更后立即恢复前置检索（此前失败留下的冷却不再生效）
    reset_kb_failure_cache()
    return _config_out(cfg)


# ---------- 第三方知识库（多连接） ----------
def _third_party_out(row: ThirdPartyKnowledgeBase) -> ThirdPartyKbOut:
    return ThirdPartyKbOut(
        id=row.id,
        name=row.name,
        enabled=row.enabled,
        provider=row.provider,
        provider_label=_provider_label(row.provider),
        base_url=row.base_url,
        api_key=mask_api_key(row.api_key),
        has_api_key=bool(row.api_key),
        dataset_id=row.dataset_id,
        dataset_name=row.dataset_name,
        top_k=row.top_k,
        score_threshold=row.score_threshold,
        timeout_s=row.timeout_s,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _third_party_name(body: ThirdPartyKbIn) -> str:
    """展示名称：用户填写优先，否则回退到数据集名或服务商名。"""
    return (
        body.name.strip()
        or body.dataset_name.strip()
        or _provider_label(body.provider)
    )


def _validate_third_party(body: ThirdPartyKbIn) -> None:
    if not body.base_url.strip():
        raise HTTPException(status_code=400, detail="请填写服务地址（Base URL）")
    if not body.api_key.strip():
        raise HTTPException(status_code=400, detail="请填写 API Key")
    if not body.dataset_id.strip():
        raise HTTPException(status_code=400, detail="请选择要连接的知识库")


def _get_third_party(db: Session, tp_id: str) -> ThirdPartyKnowledgeBase:
    row = db.get(ThirdPartyKnowledgeBase, tp_id)
    if row is None:
        raise HTTPException(status_code=404, detail="第三方知识库不存在")
    return row


@router.get("/third-party", response_model=list[ThirdPartyKbOut])
def list_third_party(db: Session = Depends(get_db)) -> list[ThirdPartyKbOut]:
    rows = (
        db.query(ThirdPartyKnowledgeBase)
        .order_by(ThirdPartyKnowledgeBase.created_at)
        .all()
    )
    return [_third_party_out(row) for row in rows]


@router.get("/third-party/{tp_id}/secret")
def reveal_third_party_key(tp_id: str, db: Session = Depends(get_db)) -> dict:
    """按用户显式点击返回明文密钥，用于「点击眼睛查看已保存 Key」。"""
    row = _get_third_party(db, tp_id)
    return {"api_key": row.api_key}


@router.post("/third-party", response_model=ThirdPartyKbOut, status_code=201)
def create_third_party(body: ThirdPartyKbIn, db: Session = Depends(get_db)) -> ThirdPartyKbOut:
    _validate_third_party(body)
    row = ThirdPartyKnowledgeBase(
        name=_third_party_name(body),
        enabled=body.enabled,
        provider=body.provider,
        base_url=normalize_base_url(body.base_url),
        api_key=body.api_key.strip(),
        dataset_id=body.dataset_id.strip(),
        dataset_name=body.dataset_name.strip(),
        top_k=body.top_k,
        score_threshold=body.score_threshold,
        timeout_s=body.timeout_s,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    reset_kb_failure_cache()
    return _third_party_out(row)


@router.put("/third-party/{tp_id}", response_model=ThirdPartyKbOut)
def update_third_party(
    tp_id: str, body: ThirdPartyKbIn, db: Session = Depends(get_db)
) -> ThirdPartyKbOut:
    row = _get_third_party(db, tp_id)
    # 留空或回传掩码表示沿用已保存密钥
    key = _resolve_key(body.api_key, row)
    if not key:
        raise HTTPException(status_code=400, detail="请填写 API Key")
    if not body.base_url.strip():
        raise HTTPException(status_code=400, detail="请填写服务地址（Base URL）")
    if not body.dataset_id.strip():
        raise HTTPException(status_code=400, detail="请选择要连接的知识库")

    row.name = _third_party_name(body)
    row.enabled = body.enabled
    row.provider = body.provider
    row.base_url = normalize_base_url(body.base_url)
    row.api_key = key
    row.dataset_id = body.dataset_id.strip()
    row.dataset_name = body.dataset_name.strip()
    row.top_k = body.top_k
    row.score_threshold = body.score_threshold
    row.timeout_s = body.timeout_s
    db.commit()
    db.refresh(row)
    reset_kb_failure_cache()
    return _third_party_out(row)


@router.delete("/third-party/{tp_id}", status_code=204)
def delete_third_party(tp_id: str, db: Session = Depends(get_db)) -> None:
    row = _get_third_party(db, tp_id)
    # 删除后解绑引用该连接的预设，避免留下失效的知识库范围
    db.query(Preset).filter(Preset.kb_dataset_id == f"tp:{tp_id}").update(
        {Preset.kb_dataset_id: None, Preset.kb_dataset_name: None},
        synchronize_session=False,
    )
    db.delete(row)
    db.commit()
    reset_kb_failure_cache()


@router.get("/providers", response_model=list[KnowledgeBaseProviderOut])
def list_providers() -> list[dict]:
    """可对接的知识库服务商与填写提示；auto 表示自动识别。"""
    auto_meta = {
        "label": "自动识别",
        "description": "只需填写服务地址与 API Key，平台自动识别 RAGFlow / Dify / WeKnora",
        "base_url_hint": "http://host、完整 API 地址，或 WeKnora 的 MCP 端点 http://host/mcp/<id>",
        "api_key_hint": "对应知识库平台的 API Key；WeKnora MCP 端点填 mcp_ 开头的令牌",
        "dataset_label": "知识库",
    }
    return [
        {"provider": AUTO_PROVIDER, **auto_meta},
        *[{"provider": key, **meta} for key, meta in PROVIDERS.items()],
    ]


def _own_datasets(db: Session) -> list[dict]:
    """自有知识库也作为可绑定的数据集，id 以 own: 前缀区分来源。"""
    from sqlalchemy import func

    from ..models import KnowledgeBase, KnowledgeChunk, KnowledgeDocument, KnowledgeQaPair

    rows = db.query(KnowledgeBase).filter(KnowledgeBase.enabled.is_(True)).all()
    if not rows:
        return []
    ids = [row.id for row in rows]
    docs = dict(
        db.query(KnowledgeDocument.kb_id, func.count(KnowledgeDocument.id))
        .filter(KnowledgeDocument.kb_id.in_(ids))
        .group_by(KnowledgeDocument.kb_id)
        .all()
    )
    chunks = dict(
        db.query(KnowledgeChunk.kb_id, func.count(KnowledgeChunk.id))
        .filter(KnowledgeChunk.kb_id.in_(ids))
        .group_by(KnowledgeChunk.kb_id)
        .all()
    )
    qa_pairs = dict(
        db.query(KnowledgeQaPair.kb_id, func.count(KnowledgeQaPair.id))
        .filter(KnowledgeQaPair.kb_id.in_(ids))
        .group_by(KnowledgeQaPair.kb_id)
        .all()
    )
    result = []
    for row in rows:
        is_qa = (row.kb_type or "document") == "qa"
        qa_count = int(qa_pairs.get(row.id) or 0)
        if is_qa:
            summary = f"平台自有知识库 · 问答类型（{qa_count} 条问答）"
        else:
            summary = f"平台自有知识库 · 文档类型（{int(chunks.get(row.id) or 0)} 个切片）"
        result.append(
            {
                "id": f"own:{row.id}",
                "name": f"[自有] {row.name}",
                "description": row.description or summary,
                "document_count": int(docs.get(row.id) or 0),
                "chunk_count": int(chunks.get(row.id) or 0) + qa_count,
            }
        )
    return result


def _third_party_datasets(db: Session) -> list[dict]:
    """已保存的第三方知识库连接，按 ``tp:<id>`` 供预设绑定。"""
    rows = (
        db.query(ThirdPartyKnowledgeBase)
        .order_by(ThirdPartyKnowledgeBase.created_at)
        .all()
    )
    result = []
    for row in rows:
        dataset = row.dataset_name or row.dataset_id or "未选择知识库"
        label = _provider_label(row.provider)
        summary = f"第三方知识库 · {label}（{dataset}）"
        if not row.enabled:
            summary += " · 已停用"
        result.append(
            {
                "id": f"tp:{row.id}",
                "name": f"[第三方] {row.name or dataset}",
                "description": summary,
                "document_count": 0,
                "chunk_count": 0,
            }
        )
    return result


@router.get("/datasets", response_model=KnowledgeBaseDatasetListOut)
def list_saved_datasets(db: Session = Depends(get_db)) -> KnowledgeBaseDatasetListOut:
    """可绑定的知识库：平台自有 + 已保存的第三方连接。

    不再在列表接口实时访问外部服务，避免第三方不可达时拖慢预设编辑页；
    第三方连接在「添加第三方知识库」时已通过拉取列表完成校验。
    """
    combined = _own_datasets(db) + _third_party_datasets(db)
    cfg = get_config(db)
    # 兼容历史单例配置：尚未迁移时仍允许绑定原始数据集 id
    if cfg.dataset_id:
        migrated = (
            db.query(ThirdPartyKnowledgeBase)
            .filter(ThirdPartyKnowledgeBase.dataset_id == cfg.dataset_id)
            .first()
        )
        if migrated is None:
            combined.append(
                {
                    "id": cfg.dataset_id,
                    "name": cfg.dataset_name or cfg.dataset_id,
                    "description": "历史第三方知识库配置（建议重新添加为独立连接）",
                    "document_count": 0,
                    "chunk_count": 0,
                }
            )
    return KnowledgeBaseDatasetListOut(
        datasets=combined,
        total=len(combined),
        provider="",
        provider_label="",
    )


@router.post("/datasets", response_model=KnowledgeBaseDatasetListOut)
def fetch_datasets(body: KnowledgeBaseConnectionIn, db: Session = Depends(get_db)) -> KnowledgeBaseDatasetListOut:
    """按表单连接参数实时拉取知识库列表（无需先保存）；provider=auto 时自动识别。"""
    saved = get_config(db)
    try:
        provider, _base, rows = resolve_datasets(_connection(body, saved))
    except KnowledgeBaseError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return KnowledgeBaseDatasetListOut(
        datasets=rows,
        total=len(rows),
        provider=provider,
        provider_label=_provider_label(provider),
    )


@router.post("/test", response_model=KnowledgeBaseTestOut)
def run_test(body: KnowledgeBaseTestIn, db: Session = Depends(get_db)) -> KnowledgeBaseTestOut:
    """测试连通性，并按需检索一条样例问题验证效果。"""
    saved = get_config(db)
    cfg = _connection(body, saved)
    dataset_id = body.dataset_id.strip()
    if not dataset_id and saved.provider == body.provider:
        dataset_id = saved.dataset_id
    cfg.update(
        {
            "dataset_id": dataset_id,
            "dataset_name": saved.dataset_name if saved.provider == body.provider else "",
            "top_k": body.top_k,
            "score_threshold": body.score_threshold,
        }
    )
    try:
        result = test_connection(
            cfg,
            question=body.question,
            dataset_id=dataset_id,
            top_k=body.top_k,
            score_threshold=body.score_threshold,
        )
    except KnowledgeBaseError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    # 连接测试通过说明服务已恢复：清掉冷却，下一轮对话重新做前置检索
    reset_kb_failure_cache()
    return KnowledgeBaseTestOut(**result)
