"""嵌入模型调用：复用平台已配置的 OpenAI 兼容模型（如 text-embedding-v3）。

平台不单独维护嵌入密钥：从模型配置表里取 ``base_url`` / ``api_key`` / ``model``，
按 ``/embeddings`` 协议批量取向量。所有失败都转成可读中文，由上层降级。
"""
from __future__ import annotations

import logging
import re
from typing import Any

import httpx

log = logging.getLogger(__name__)

# 模型名命中这些关键字即视为嵌入模型
_EMBEDDING_RE = re.compile(r"embed|bge|gte|m3e|text2vec|e5-", re.I)
# DashScope 等厂商单次批量有上限，统一按 10 条切分
BATCH_SIZE = 10


class EmbeddingError(Exception):
    """嵌入模型调用失败（配置缺失 / 网络 / 响应异常）。"""


def is_embedding_model(model: str) -> bool:
    return bool(_EMBEDDING_RE.search(model or ""))


def _val(cfg: Any, field: str, default: Any = "") -> Any:
    if isinstance(cfg, dict):
        return cfg.get(field, default)
    return getattr(cfg, field, default)


def resolve_model(db: Any, model_id: str | None = None) -> Any:
    """按 id 取模型配置；未指定时返回第一个可用的嵌入模型。"""
    from ..models import ModelConfig

    if model_id:
        row = db.get(ModelConfig, model_id)
        if row is None:
            raise EmbeddingError("所选嵌入模型不存在，请重新选择")
        return row
    rows = db.query(ModelConfig).order_by(ModelConfig.created_at).all()
    for row in rows:
        if is_embedding_model(row.model):
            return row
    return None


def list_embedding_models(db: Any) -> list[dict[str, Any]]:
    """给前端下拉用的嵌入模型列表（不含密钥）。"""
    from ..models import ModelConfig

    rows = db.query(ModelConfig).order_by(ModelConfig.created_at).all()
    result: list[dict[str, Any]] = []
    for row in rows:
        if not is_embedding_model(row.model):
            continue
        result.append(
            {
                "id": row.id,
                "name": row.name,
                "provider": row.provider,
                "model": row.model,
                "is_default": bool(row.is_active),
            }
        )
    return result


def _endpoint(cfg: Any) -> tuple[str, str, str]:
    """返回 (base_url, api_key, model)；base_url 缺失时按厂商目录兜底。"""
    base = str(_val(cfg, "base_url", "") or "").strip().rstrip("/")
    key = str(_val(cfg, "api_key", "") or "").strip()
    model = str(_val(cfg, "model", "") or "").strip()
    if not base:
        from .provider_hub import PROVIDERS

        meta = PROVIDERS.get(str(_val(cfg, "provider", "") or "")) or {}
        base = str(meta.get("base_url") or "").rstrip("/")
    if not base:
        raise EmbeddingError("嵌入模型缺少服务地址，请在模型配置中补全 Base URL")
    if not key:
        raise EmbeddingError("嵌入模型缺少 API Key，请在模型配置中补全")
    if not model:
        raise EmbeddingError("嵌入模型名称为空，请在模型配置中补全")
    return base, key, model


def embed_texts(cfg: Any, texts: list[str], timeout: float = 60.0) -> list[list[float]]:
    """批量取向量，返回顺序与输入一致。"""
    items = [str(text or "") for text in texts]
    if not items:
        return []
    base, key, model = _endpoint(cfg)
    vectors: list[list[float]] = []
    try:
        with httpx.Client(
            timeout=httpx.Timeout(timeout, connect=min(5.0, timeout)),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        ) as client:
            for start in range(0, len(items), BATCH_SIZE):
                batch = items[start : start + BATCH_SIZE]
                resp = client.post(
                    f"{base}/embeddings",
                    json={"model": model, "input": batch, "encoding_format": "float"},
                )
                if resp.status_code >= 400:
                    detail = (resp.text or "")[:200]
                    if resp.status_code in (401, 403):
                        raise EmbeddingError(
                            f"嵌入模型鉴权失败（HTTP {resp.status_code}），请检查 API Key"
                        )
                    raise EmbeddingError(
                        f"嵌入模型返回 HTTP {resp.status_code}: {detail}"
                    )
                payload = resp.json()
                rows = payload.get("data") if isinstance(payload, dict) else None
                if not isinstance(rows, list) or len(rows) != len(batch):
                    raise EmbeddingError("嵌入模型返回数据格式异常")
                for row in sorted(rows, key=lambda item: item.get("index", 0)):
                    vector = row.get("embedding") if isinstance(row, dict) else None
                    if not isinstance(vector, list) or not vector:
                        raise EmbeddingError("嵌入模型返回空向量")
                    vectors.append([float(value) for value in vector])
    except httpx.TimeoutException as exc:
        raise EmbeddingError("调用嵌入模型超时，请检查服务地址与网络") from exc
    except httpx.HTTPError as exc:
        raise EmbeddingError(f"调用嵌入模型失败：{exc}") from exc
    except (ValueError, TypeError) as exc:
        raise EmbeddingError(f"嵌入模型响应无法解析：{exc}") from exc
    return vectors


def embed_query(cfg: Any, text: str, timeout: float = 30.0) -> list[float]:
    vectors = embed_texts(cfg, [text], timeout=timeout)
    return vectors[0] if vectors else []
