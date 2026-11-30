"""短信平台配置 API：通道选择、凭据读写与测试发送。

配置为单例行（id=default）；密钥类字段只入库不回显，读取统一返回掩码，
保存时传回掩码或留空表示沿用原值。
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.sms_auth import (
    PROVIDERS,
    SmsError,
    get_config,
    mask_secret,
    normalize_phone,
    resolve_secret,
    send_code,
)
from ..database import get_db

router = APIRouter(prefix="/api/sms", tags=["sms"])

_SECRET_FIELDS = ("webhook_token", "huawei_app_secret", "aliyun_access_key_secret")


class SmsConfigIn(BaseModel):
    enabled: bool = False
    provider: str = Field(default="debug", max_length=16)
    code_ttl_sec: int = Field(default=300, ge=30, le=1800)
    resend_sec: int = Field(default=60, ge=10, le=600)
    template_param: str = Field(default="code", max_length=32)
    webhook_url: str = Field(default="", max_length=512)
    webhook_token: str = Field(default="", max_length=256)
    huawei_app_key: str = Field(default="", max_length=256)
    huawei_app_secret: str = Field(default="", max_length=256)
    huawei_app_url: str = Field(default="", max_length=512)
    huawei_sender: str = Field(default="", max_length=64)
    huawei_signature: str = Field(default="", max_length=128)
    huawei_template_id: str = Field(default="", max_length=64)
    aliyun_access_key_id: str = Field(default="", max_length=256)
    aliyun_access_key_secret: str = Field(default="", max_length=256)
    aliyun_region: str = Field(default="cn-hangzhou", max_length=64)
    aliyun_sign_name: str = Field(default="", max_length=128)
    aliyun_template_code: str = Field(default="", max_length=64)


class SmsConfigOut(SmsConfigIn):
    updated_at: datetime | None = None


class SmsTestIn(BaseModel):
    phone: str = Field(min_length=6, max_length=32)
    # 可选：直接测试尚未保存的表单配置（密钥传掩码时沿用已保存值）
    config: SmsConfigIn | None = None


class SmsTestOut(BaseModel):
    ok: bool = True
    provider: str = "debug"
    provider_label: str = ""
    delivered: bool = False
    debug_code: str = ""
    message: str = ""


def _to_out(cfg) -> SmsConfigOut:
    data = {
        "enabled": cfg.enabled,
        "provider": cfg.provider,
        "code_ttl_sec": cfg.code_ttl_sec,
        "resend_sec": cfg.resend_sec,
        "template_param": cfg.template_param,
        "webhook_url": cfg.webhook_url,
        "huawei_app_key": cfg.huawei_app_key,
        "huawei_app_url": cfg.huawei_app_url,
        "huawei_sender": cfg.huawei_sender,
        "huawei_signature": cfg.huawei_signature,
        "huawei_template_id": cfg.huawei_template_id,
        "aliyun_access_key_id": cfg.aliyun_access_key_id,
        "aliyun_region": cfg.aliyun_region,
        "aliyun_sign_name": cfg.aliyun_sign_name,
        "aliyun_template_code": cfg.aliyun_template_code,
        "updated_at": cfg.updated_at,
    }
    for field in _SECRET_FIELDS:
        data[field] = mask_secret(getattr(cfg, field, ""))
    return SmsConfigOut(**data)


@router.get("/providers")
def list_providers() -> list[dict]:
    """可对接的短信平台与说明。"""
    return [{"provider": key, **meta} for key, meta in PROVIDERS.items()]


@router.get("/config", response_model=SmsConfigOut)
def read_config(db: Session = Depends(get_db)) -> SmsConfigOut:
    return _to_out(get_config(db))


@router.put("/config", response_model=SmsConfigOut)
def update_config(body: SmsConfigIn, db: Session = Depends(get_db)) -> SmsConfigOut:
    """保存短信平台配置；权限由全局 RBAC 中间件按路径校验。"""
    if body.provider not in PROVIDERS:
        raise HTTPException(status_code=400, detail=f"不支持的短信平台：{body.provider}")
    cfg = get_config(db)
    cfg.enabled = body.enabled
    cfg.provider = body.provider
    cfg.code_ttl_sec = body.code_ttl_sec
    cfg.resend_sec = body.resend_sec
    cfg.template_param = (body.template_param or "code").strip() or "code"
    cfg.webhook_url = body.webhook_url.strip()
    cfg.huawei_app_key = body.huawei_app_key.strip()
    cfg.huawei_app_url = body.huawei_app_url.strip() or cfg.huawei_app_url
    cfg.huawei_sender = body.huawei_sender.strip()
    cfg.huawei_signature = body.huawei_signature.strip()
    cfg.huawei_template_id = body.huawei_template_id.strip()
    cfg.aliyun_access_key_id = body.aliyun_access_key_id.strip()
    cfg.aliyun_region = body.aliyun_region.strip() or "cn-hangzhou"
    cfg.aliyun_sign_name = body.aliyun_sign_name.strip()
    cfg.aliyun_template_code = body.aliyun_template_code.strip()
    for field in _SECRET_FIELDS:
        setattr(cfg, field, resolve_secret(getattr(body, field), getattr(cfg, field, "")))
    db.commit()
    db.refresh(cfg)
    return _to_out(cfg)


@router.post("/test", response_model=SmsTestOut)
def send_test(body: SmsTestIn, db: Session = Depends(get_db)) -> SmsTestOut:
    """用当前配置发送一条测试短信（固定测试验证码 123456，不影响登录验证码）。"""
    try:
        phone = normalize_phone(body.phone)
    except SmsError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    cfg = get_config(db)
    if body.config is not None:
        provider = body.config.provider
        if provider not in PROVIDERS:
            raise HTTPException(status_code=400, detail=f"不支持的短信平台：{provider}")
        probe = type("SmsProbe", (), {})()
        for column in cfg.__table__.columns.keys():
            setattr(probe, column, getattr(body.config, column, "") or getattr(cfg, column))
        for field in _SECRET_FIELDS:
            setattr(probe, field, resolve_secret(getattr(body.config, field), getattr(cfg, field, "")))
    else:
        provider = cfg.provider
        probe = type("SmsProbe", (), {})()
        for column in cfg.__table__.columns.keys():
            setattr(probe, column, getattr(cfg, column))
    # 测试发送忽略「登录是否启用」，但需要真实走对应通道
    probe.enabled = True
    delivered, error = send_code(probe, phone, "123456")
    label = PROVIDERS.get(provider, {}).get("label", provider)
    if error:
        raise HTTPException(status_code=400, detail=error)
    return SmsTestOut(
        provider=provider,
        provider_label=label,
        delivered=delivered,
        debug_code="" if delivered else "123456",
        message=(
            f"已通过{label}下发测试短信"
            if delivered
            else "当前为调试模式，未发送真实短信"
        ),
    )
