"""模型配置 API：CRUD + 激活（全局默认）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import ModelConfig
from ..schemas import (
    ModelConfigIn,
    ModelConfigOut,
    ProviderConnectIn,
    ProviderOptionOut,
)

router = APIRouter(prefix="/api/models", tags=["models"])


def _get(db: Session, config_id: str) -> ModelConfig:
    cfg = db.get(ModelConfig, config_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail="模型配置不存在")
    return cfg


@router.get("", response_model=list[ModelConfigOut])
def list_configs(db: Session = Depends(get_db)) -> list[ModelConfig]:
    return db.query(ModelConfig).order_by(ModelConfig.created_at).all()


@router.post("", response_model=ModelConfigOut, status_code=201)
def create_config(body: ModelConfigIn, db: Session = Depends(get_db)) -> ModelConfig:
    if db.query(ModelConfig).filter(ModelConfig.name == body.name).first():
        raise HTTPException(status_code=409, detail=f"配置名已存在: {body.name}")
    cfg = ModelConfig(**body.model_dump())
    # 首个配置自动设为默认
    if db.query(ModelConfig).count() == 0:
        cfg.is_active = True
    db.add(cfg)
    db.commit()
    db.refresh(cfg)
    return cfg


@router.put("/{config_id}", response_model=ModelConfigOut)
def update_config(config_id: str, body: ModelConfigIn, db: Session = Depends(get_db)) -> ModelConfig:
    cfg = _get(db, config_id)
    for field, value in body.model_dump().items():
        setattr(cfg, field, value)
    db.commit()
    db.refresh(cfg)
    return cfg


@router.post("/{config_id}/activate", response_model=ModelConfigOut)
def activate_config(config_id: str, db: Session = Depends(get_db)) -> ModelConfig:
    cfg = _get(db, config_id)
    db.query(ModelConfig).update({ModelConfig.is_active: False})
    cfg.is_active = True
    db.commit()
    db.refresh(cfg)
    return cfg


@router.delete("/{config_id}", status_code=204)
def delete_config(config_id: str, db: Session = Depends(get_db)) -> None:
    db.delete(_get(db, config_id))
    db.commit()


# ---------- 第三方厂商接入（选择厂商 + 粘贴 API Key） ----------
@router.get("/providers", response_model=list[ProviderOptionOut])
def list_provider_options() -> list[dict]:
    """返回可下拉选择的 OpenAI 兼容厂商目录（含常用模型）。"""
    from ..core.provider_hub import list_providers

    return list_providers()


@router.post("/providers/connect", response_model=ModelConfigOut, status_code=201)
def connect_provider(body: ProviderConnectIn, db: Session = Depends(get_db)) -> ModelConfig:
    """一键接入：按所选厂商 + 模型落库（同厂商同模型已存在则仅更新密钥）。"""
    from ..core.provider_hub import PROVIDERS

    meta = PROVIDERS.get(body.provider)
    if meta is None:
        raise HTTPException(status_code=400, detail=f"不支持的厂商: {body.provider}")
    base_url = meta["base_url"]
    existing = (
        db.query(ModelConfig)
        .filter(
            ModelConfig.provider == body.provider,
            ModelConfig.model == body.model,
            ModelConfig.base_url == base_url,
        )
        .first()
    )
    if existing is not None:
        existing.api_key = body.api_key
        db.commit()
        db.refresh(existing)
        return existing

    name = (body.name or f"{meta['label']} · {body.model}").strip()[:64]
    if db.query(ModelConfig).filter(ModelConfig.name == name).first():
        name = f"{name[:56]}-{db.query(ModelConfig).count() + 1}"
    cfg = ModelConfig(
        name=name,
        provider=body.provider,
        model=body.model,
        base_url=base_url,
        api_key=body.api_key,
    )
    if db.query(ModelConfig).count() == 0:
        cfg.is_active = True
    db.add(cfg)
    db.commit()
    db.refresh(cfg)
    return cfg


# ---------- 连接测试 ----------
@router.post("/test")
async def test_unsaved_config(body: ModelConfigIn) -> dict:
    """测试未保存的配置（编辑对话框中直接测试）。"""
    from ..core.model_probe import probe_model_config

    return await probe_model_config(body.provider, body.model, body.base_url, body.api_key)


@router.post("/{config_id}/test")
async def test_saved_config(config_id: str, db: Session = Depends(get_db)) -> dict:
    """测试已保存的配置。"""
    from ..core.model_probe import probe_model_config

    cfg = _get(db, config_id)
    return await probe_model_config(cfg.provider, cfg.model, cfg.base_url, cfg.api_key)
