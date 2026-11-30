"""联网搜索 API：配置读写、引擎列表与真实检索测试。

配置为单例行（id=default），api_key 只入库不回显；前端再次保存时若传回掩码
或留空，则保留原密钥。搜索引擎能力参考 WeKnora 的 provider 注册表。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..core.web_search import (
    PROVIDERS,
    WebSearchError,
    check_config,
    config_brief,
    get_config,
    mask_api_key,
    normalize_base_url,
    provider_label,
    test_connection,
)
from ..database import get_db
from ..models import WebSearchConfig
from ..schemas import (
    WebSearchConfigIn,
    WebSearchConfigOut,
    WebSearchProviderOut,
    WebSearchTestIn,
    WebSearchTestOut,
)

router = APIRouter(prefix="/api/web-search", tags=["web-search"])


def _config_out(cfg: WebSearchConfig) -> WebSearchConfigOut:
    brief = config_brief(cfg)
    return WebSearchConfigOut(
        enabled=cfg.enabled,
        provider=cfg.provider,
        api_key=mask_api_key(cfg.api_key),
        has_api_key=bool(cfg.api_key),
        provider_label=provider_label(cfg.provider),
        configured=brief["configured"],
        base_url=cfg.base_url,
        proxy_url=cfg.proxy_url,
        max_results=cfg.max_results,
        include_date=cfg.include_date,
        timeout_s=cfg.timeout_s,
        blacklist=list(cfg.blacklist or []),
        updated_at=cfg.updated_at,
    )


def _resolve_key(submitted: str, saved: WebSearchConfig) -> str:
    """空值或掩码值都视为「沿用已保存的密钥」。"""
    value = (submitted or "").strip()
    if not value or "****" in value:
        return saved.api_key
    return value


@router.get("/config", response_model=WebSearchConfigOut)
def read_config(db: Session = Depends(get_db)) -> WebSearchConfigOut:
    return _config_out(get_config(db))


@router.put("/config", response_model=WebSearchConfigOut)
def save_config(payload: WebSearchConfigIn, db: Session = Depends(get_db)) -> WebSearchConfigOut:
    cfg = get_config(db)
    provider = (payload.provider or "bing_rss").strip().lower()
    api_key = _resolve_key(payload.api_key, cfg)
    base_url = normalize_base_url(payload.base_url)
    proxy_url = (payload.proxy_url or "").strip()
    blacklist = [item.strip() for item in payload.blacklist if item and item.strip()]
    candidate = {
        "provider": provider,
        "api_key": api_key,
        "base_url": base_url,
        "max_results": payload.max_results,
        "include_date": payload.include_date,
        "timeout_s": payload.timeout_s,
    }
    try:
        check_config(candidate)
    except WebSearchError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    cfg.enabled = payload.enabled
    cfg.provider = provider
    cfg.api_key = api_key
    cfg.base_url = base_url
    cfg.proxy_url = proxy_url
    cfg.max_results = payload.max_results
    cfg.include_date = payload.include_date
    cfg.timeout_s = payload.timeout_s
    cfg.blacklist = blacklist
    db.commit()
    db.refresh(cfg)
    return _config_out(cfg)


@router.get("/providers", response_model=list[WebSearchProviderOut])
def list_providers() -> list[WebSearchProviderOut]:
    return [
        WebSearchProviderOut(provider=key, **meta) for key, meta in PROVIDERS.items()
    ]


@router.post("/test", response_model=WebSearchTestOut)
def run_test(payload: WebSearchTestIn, db: Session = Depends(get_db)) -> WebSearchTestOut:
    cfg = get_config(db)
    provider = (payload.provider or cfg.provider or "bing_rss").strip().lower()
    probe = {
        "provider": provider,
        "api_key": _resolve_key(payload.api_key, cfg),
        "base_url": normalize_base_url(payload.base_url) or cfg.base_url,
        "proxy_url": (payload.proxy_url or "").strip() or cfg.proxy_url,
        "max_results": payload.max_results,
        "include_date": cfg.include_date,
        "timeout_s": payload.timeout_s,
        # 测试与正式检索保持一致：命中黑名单的域名同样被过滤
        "blacklist": list(cfg.blacklist or []),
    }
    try:
        result = test_connection(probe, payload.query)
    except WebSearchError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return WebSearchTestOut(**result)
