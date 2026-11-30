"""知识库对接适配层：RAGFlow / Dify / WeKnora。

平台只保存一份单例配置（provider + base_url + api_key + dataset），
设置页与内置插件能力都通过本模块的 ``list_datasets`` / ``search`` 访问，
把各家接口差异收敛在这里，避免扩散到业务代码。

约定：
- RAGFlow 的 Base URL 不带 ``/api`` 前缀，内部自动拼接 ``/api/v1``；
- Dify 的 Base URL 形如 ``http://host/v1``，知识库 Key 为数据集级 Key；
- WeKnora 的 Base URL 需带 ``/api/v1``，鉴权头为 ``X-API-Key``；
  也支持控制台签发的 MCP 端点（``.../mcp/<id>`` + ``mcp_`` 开头令牌），走 JSON-RPC 工具调用。
"""
from __future__ import annotations

import json
import time
from typing import Any

import httpx

PROVIDERS: dict[str, dict[str, str]] = {
    "ragflow": {
        "label": "RAGFlow",
        "description": "开源 RAG 引擎，按知识库（dataset）做语义检索",
        "base_url_hint": "http://ragflow.example.com（不要带 /api 前缀）",
        "api_key_hint": "以 ragflow- 开头的 API Key",
        "dataset_label": "知识库",
    },
    "dify": {
        "label": "Dify",
        "description": "Dify 知识库检索 API，使用数据集级 API Key",
        "base_url_hint": "http://dify.example.com/v1",
        "api_key_hint": "Dify 知识库 API Key（dataset- 开头）",
        "dataset_label": "数据集",
    },
    "weknora": {
        "label": "WeKnora",
        "description": "腾讯开源知识库，混合检索向量与关键词，支持 REST API Key 或 MCP 令牌",
        "base_url_hint": "http://weknora.example.com/api/v1（或 MCP 端点 http://host/mcp/<id>）",
        "api_key_hint": "WeKnora API Key（X-API-Key），或 mcp_ 开头的 MCP 令牌",
        "dataset_label": "知识库",
    },
}


class KnowledgeBaseError(Exception):
    """知识库对接失败：连接、鉴权或响应解析错误。"""


# ---------------------------------------------------------------- 配置读取
def _val(config: Any, field: str, default: Any = "") -> Any:
    """同时兼容 ORM 对象与 dict 的字段读取。"""
    if isinstance(config, dict):
        return config.get(field, default)
    return getattr(config, field, default)


def _label(provider: str) -> str:
    return (PROVIDERS.get(provider) or {}).get("label", provider)


def normalize_base_url(url: str) -> str:
    """去掉首尾空白与末尾斜杠，缺少协议时补 http://。"""
    value = (url or "").strip().rstrip("/")
    if value and "://" not in value:
        value = f"http://{value}"
    return value


def mask_api_key(key: str) -> str:
    """密钥掩码：保留前 4 与后 4 位，中间固定 ****。"""
    value = (key or "").strip()
    if not value:
        return ""
    if len(value) <= 8:
        return "****"
    return f"{value[:4]}****{value[-4:]}"


def _is_masked(key: str) -> bool:
    return "****" in (key or "")


def _sanitize(text: str, api_key: str) -> str:
    """错误信息脱敏：避免把密钥回显给前端或日志。"""
    key = (api_key or "").strip()
    if key and key in text:
        text = text.replace(key, "***")
    return text


# ---------------------------------------------------------------- HTTP 基础
def _headers(provider: str, api_key: str) -> dict[str, str]:
    if provider == "weknora":
        return {"X-API-Key": api_key, "Content-Type": "application/json"}
    return {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}


def _request_json(
    method: str,
    url: str,
    *,
    provider: str,
    api_key: str,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
    timeout: float = 20.0,
) -> Any:
    """发起请求并返回 JSON；统一把网络/HTTP 错误转成可读中文。"""
    label = _label(provider)
    try:
        with httpx.Client(
            timeout=httpx.Timeout(timeout, connect=min(5.0, timeout)),
            follow_redirects=True,
        ) as client:
            resp = client.request(
                method,
                url,
                headers=_headers(provider, api_key),
                params=params,
                json=body,
            )
    except httpx.TimeoutException:
        raise KnowledgeBaseError(
            f"连接 {label} 超时（{timeout:.0f}s），请检查服务地址、网络与超时设置"
        )
    except httpx.HTTPError as exc:
        raise KnowledgeBaseError(f"无法连接 {label}: {_sanitize(str(exc), api_key)}")

    if resp.status_code >= 400:
        detail = ""
        try:
            payload = resp.json()
            if isinstance(payload, dict):
                detail = str(
                    payload.get("message")
                    or payload.get("msg")
                    or payload.get("detail")
                    or payload.get("error")
                    or ""
                )
                if not detail:
                    detail = str(payload)[:300]
        except Exception:
            detail = (resp.text or "")[:300]
        if resp.status_code in (401, 403):
            raise KnowledgeBaseError(
                f"{label} 鉴权失败（HTTP {resp.status_code}），请检查 API Key 与权限"
            )
        raise KnowledgeBaseError(
            f"{label} 返回 HTTP {resp.status_code}: {_sanitize(detail, api_key)}"
        )
    try:
        return resp.json()
    except Exception:
        raise KnowledgeBaseError(
            f"{label} 返回非 JSON 内容: {_sanitize((resp.text or '')[:200], api_key)}"
        )


def _dataset(
    dataset_id: Any,
    name: Any,
    *,
    document_count: Any = None,
    chunk_count: Any = None,
    description: Any = "",
) -> dict[str, Any]:
    def _int(value: Any) -> int:
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    return {
        "id": str(dataset_id or ""),
        "name": str(name or dataset_id or ""),
        "document_count": _int(document_count),
        "chunk_count": _int(chunk_count),
        "description": str(description or ""),
    }


# ---------------------------------------------------------------- RAGFlow
def _ragflow_datasets(cfg: Any, base: str, key: str, timeout: float) -> list[dict]:
    payload = _request_json(
        "GET",
        f"{base}/api/v1/datasets",
        provider="ragflow",
        api_key=key,
        params={"page": 1, "page_size": 100},
        timeout=timeout,
    )
    if isinstance(payload, dict) and payload.get("code") not in (0, None):
        raise KnowledgeBaseError(f"RAGFlow 返回错误: {payload.get('message') or payload.get('code')}")
    rows = payload.get("data") if isinstance(payload, dict) else payload
    if isinstance(rows, dict):
        rows = rows.get("datasets") or []
    return [
        _dataset(
            row.get("id"),
            row.get("name"),
            document_count=row.get("document_count"),
            chunk_count=row.get("chunk_count"),
            description=row.get("description"),
        )
        for row in (rows or [])
        if isinstance(row, dict)
    ]


def _ragflow_search(
    cfg: Any, base: str, key: str, dataset_id: str, question: str, top_k: int, threshold: float, timeout: float
) -> list[dict]:
    body: dict[str, Any] = {
        "question": question,
        "dataset_ids": [dataset_id],
        "page": 1,
        "page_size": top_k,
    }
    if threshold > 0:
        body["similarity_threshold"] = threshold
    payload = _request_json(
        "POST",
        f"{base}/api/v1/retrieval",
        provider="ragflow",
        api_key=key,
        body=body,
        timeout=timeout,
    )
    if isinstance(payload, dict) and payload.get("code") not in (0, None):
        raise KnowledgeBaseError(f"RAGFlow 检索失败: {payload.get('message') or payload.get('code')}")
    data = payload.get("data") if isinstance(payload, dict) else {}
    chunks = (data or {}).get("chunks") if isinstance(data, dict) else None
    hits: list[dict] = []
    for row in chunks or []:
        if not isinstance(row, dict):
            continue
        content = str(row.get("content") or row.get("content_with_weight") or "").strip()
        if not content:
            continue
        score = row.get("similarity")
        hits.append(
            {
                "content": content,
                "score": score,
                "source": str(row.get("document_keyword") or row.get("document_id") or ""),
                "dataset": str(row.get("dataset_name") or ""),
            }
        )
    return hits


# ---------------------------------------------------------------- Dify
def _dify_datasets(cfg: Any, base: str, key: str, timeout: float) -> list[dict]:
    payload = _request_json(
        "GET",
        f"{base}/datasets",
        provider="dify",
        api_key=key,
        params={"page": 1, "limit": 100},
        timeout=timeout,
    )
    rows = payload.get("data") if isinstance(payload, dict) else payload
    return [
        _dataset(
            row.get("id"),
            row.get("name"),
            document_count=row.get("document_count"),
            chunk_count=row.get("word_count"),
            description=row.get("description"),
        )
        for row in (rows or [])
        if isinstance(row, dict)
    ]


def _dify_search(
    cfg: Any, base: str, key: str, dataset_id: str, question: str, top_k: int, threshold: float, timeout: float
) -> list[dict]:
    payload = _request_json(
        "POST",
        f"{base}/datasets/{dataset_id}/retrieve",
        provider="dify",
        api_key=key,
        body={
            "query": {"content": question},
            "retrieval_setting": {
                "top_k": top_k,
                "score_threshold": threshold,
            },
        },
        timeout=timeout,
    )
    rows = payload.get("records") if isinstance(payload, dict) else payload
    hits: list[dict] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        segment = row.get("segment") if isinstance(row.get("segment"), dict) else {}
        content = str(segment.get("content") or row.get("content") or "").strip()
        if not content:
            continue
        document = segment.get("document") if isinstance(segment.get("document"), dict) else {}
        hits.append(
            {
                "content": content,
                "score": row.get("score"),
                "source": str(document.get("name") or ""),
                "dataset": "",
            }
        )
    return hits


# ---------------------------------------------------------------- WeKnora
def _weknora_rows(payload: Any) -> list[dict]:
    """WeKnora 统一响应 {success, data}，data 可能是数组或带列表字段的对象。"""
    if isinstance(payload, dict):
        if payload.get("success") is False:
            error = payload.get("error")
            message = error.get("message") if isinstance(error, dict) else error
            raise KnowledgeBaseError(f"WeKnora 返回错误: {message or '未知错误'}")
        data = payload.get("data")
    else:
        data = payload
    if isinstance(data, dict):
        for field in ("items", "list", "results", "knowledge_bases", "records", "chunks"):
            if isinstance(data.get(field), list):
                return data[field]
        return []
    return data if isinstance(data, list) else []


def _weknora_datasets(cfg: Any, base: str, key: str, timeout: float) -> list[dict]:
    if _is_mcp_endpoint(base, key):
        return _weknora_mcp_datasets(cfg, base, key, timeout)
    payload = _request_json(
        "GET",
        f"{base}/knowledge-bases",
        provider="weknora",
        api_key=key,
        params={"page": 1, "page_size": 100},
        timeout=timeout,
    )
    return [
        _dataset(
            row.get("id"),
            row.get("name"),
            document_count=row.get("knowledge_count") or row.get("document_count"),
            chunk_count=row.get("chunk_count"),
            description=row.get("description"),
        )
        for row in _weknora_rows(payload)
        if isinstance(row, dict)
    ]


def _weknora_search(
    cfg: Any, base: str, key: str, dataset_id: str, question: str, top_k: int, threshold: float, timeout: float
) -> list[dict]:
    if _is_mcp_endpoint(base, key):
        return _weknora_mcp_search(cfg, base, key, dataset_id, question, top_k, timeout)
    body: dict[str, Any] = {"query": question, "match_count": top_k}
    if threshold > 0:
        body["vector_threshold"] = threshold
    payload = _request_json(
        "POST",
        f"{base}/knowledge-bases/{dataset_id}/hybrid-search",
        provider="weknora",
        api_key=key,
        body=body,
        timeout=timeout,
    )
    hits: list[dict] = []
    for row in _weknora_rows(payload):
        if not isinstance(row, dict):
            continue
        content = str(row.get("content") or row.get("text") or "").strip()
        if not content:
            continue
        hits.append(
            {
                "content": content,
                "score": row.get("score") if row.get("score") is not None else row.get("similarity"),
                "source": str(
                    row.get("knowledge_title")
                    or row.get("knowledge_filename")
                    or row.get("title")
                    or row.get("knowledge_id")
                    or ""
                ),
                "dataset": "",
            }
        )
    return hits


# ---------------------------------------------------------------- WeKnora MCP
def _is_mcp_endpoint(base: str, key: str) -> bool:
    """WeKnora 控制台可签发 MCP 令牌，端点为 ``/mcp/<id>``、令牌以 mcp_ 开头。"""
    return "/mcp/" in (base or "") or (key or "").strip().startswith("mcp_")


def _sse_json(text: str) -> Any:
    """兼容 text/event-stream：取最后一条 data: 的 JSON。"""
    payload: Any = None
    for line in (text or "").splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        chunk = line[5:].strip()
        if not chunk or chunk == "[DONE]":
            continue
        try:
            payload = json.loads(chunk)
        except ValueError:
            continue
    return payload


def _mcp_post(url: str, key: str, body: dict[str, Any], timeout: float) -> Any:
    """向 MCP 端点发一条 JSON-RPC 消息，返回 result（通知类消息返回 None）。"""
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout, connect=min(5.0, timeout))) as client:
            resp = client.post(url, headers=headers, json=body)
    except httpx.TimeoutException:
        raise KnowledgeBaseError(
            f"连接 WeKnora MCP 超时（{timeout:.0f}s），请检查服务地址、网络与超时设置"
        )
    except httpx.HTTPError as exc:
        raise KnowledgeBaseError(f"无法连接 WeKnora MCP: {_sanitize(str(exc), key)}")

    if resp.status_code >= 400:
        detail = ""
        try:
            payload = resp.json()
            if isinstance(payload, dict):
                detail = str(
                    payload.get("error") or payload.get("message") or payload.get("detail") or ""
                )
        except ValueError:
            detail = resp.text[:200]
        detail = _sanitize(detail, key)
        if resp.status_code in (401, 403):
            raise KnowledgeBaseError(f"WeKnora MCP 鉴权失败：{detail or '请检查 MCP 令牌'}")
        raise KnowledgeBaseError(f"WeKnora MCP 返回 HTTP {resp.status_code}: {detail}")

    if not resp.content:
        return None
    if "text/event-stream" in (resp.headers.get("content-type") or ""):
        payload = _sse_json(resp.text)
    else:
        try:
            payload = resp.json()
        except ValueError:
            raise KnowledgeBaseError("WeKnora MCP 返回内容不是合法 JSON")
    if not isinstance(payload, dict):
        raise KnowledgeBaseError("WeKnora MCP 返回内容格式异常")
    error = payload.get("error")
    if error:
        message = error.get("message") if isinstance(error, dict) else error
        raise KnowledgeBaseError(f"WeKnora MCP 返回错误: {_sanitize(str(message or '未知错误'), key)}")
    return payload.get("result")


def _mcp_tool(base: str, key: str, tool: str, arguments: dict[str, Any], timeout: float) -> Any:
    """调用一次 MCP 工具：initialize → notifications/initialized → tools/call。"""
    _mcp_post(
        base,
        key,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "aiops-platform", "version": "1.0.0"},
            },
        },
        timeout,
    )
    _mcp_post(
        base,
        key,
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        timeout,
    )
    result = _mcp_post(
        base,
        key,
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        },
        timeout,
    )
    if not isinstance(result, dict):
        raise KnowledgeBaseError(f"WeKnora 工具 {tool} 未返回结果")

    content = result.get("content") or []
    first_text = ""
    if content and isinstance(content[0], dict):
        first_text = str(content[0].get("text") or "").strip()
    if result.get("isError"):
        raise KnowledgeBaseError(
            f"WeKnora 工具 {tool} 执行失败: {_sanitize(first_text or '未知错误', key)}"
        )

    structured = result.get("structuredContent")
    if isinstance(structured, (dict, list)):
        return structured
    if first_text:
        try:
            return json.loads(first_text)
        except ValueError:
            return first_text
    return {}


def _weknora_mcp_datasets(cfg: Any, base: str, key: str, timeout: float) -> list[dict]:
    payload = _mcp_tool(base, key, "list_knowledge_bases", {}, timeout)
    rows = payload.get("knowledge_bases") if isinstance(payload, dict) else None
    if rows is None and isinstance(payload, str):
        raise KnowledgeBaseError("WeKnora MCP 未返回知识库列表，请确认令牌已绑定知识库")
    result: list[dict] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        description = str(row.get("description") or "").strip()
        if not description:
            kb_type = str(row.get("type") or "").strip()
            caps = [str(item) for item in (row.get("capabilities") or [])]
            parts = [f"{kb_type} 类型" if kb_type else "", "、".join(caps)]
            description = " · ".join(part for part in parts if part)
        result.append(
            _dataset(
                row.get("id"),
                row.get("name"),
                document_count=row.get("document_count") or row.get("knowledge_count"),
                chunk_count=row.get("chunk_count"),
                description=description,
            )
        )
    return result


def _weknora_mcp_search(
    cfg: Any, base: str, key: str, dataset_id: str, question: str, top_k: int, timeout: float
) -> list[dict]:
    arguments: dict[str, Any] = {"query": question, "limit": top_k}
    if dataset_id:
        arguments["knowledge_base_ids"] = [dataset_id]
    payload = _mcp_tool(base, key, "search_knowledge", arguments, timeout)
    rows = payload.get("results") if isinstance(payload, dict) else payload
    hits: list[dict] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        content = str(row.get("content") or row.get("text") or "").strip()
        if not content:
            continue
        hits.append(
            {
                "content": content,
                "score": row.get("score") if row.get("score") is not None else row.get("similarity"),
                "source": str(
                    row.get("knowledge_title")
                    or row.get("knowledge_filename")
                    or row.get("title")
                    or ""
                ),
                "dataset": "",
            }
        )
    return hits


_ADAPTERS = {
    "ragflow": (_ragflow_datasets, _ragflow_search),
    "dify": (_dify_datasets, _dify_search),
    "weknora": (_weknora_datasets, _weknora_search),
}

# 第三方知识库无需指定类型/服务商：auto 表示按地址依次探测
AUTO_PROVIDER = "auto"


def _candidate_bases(provider: str, base: str) -> list[str]:
    """按各家规范推导候选地址，允许用户只填域名（如 http://host）。"""
    value = (base or "").rstrip("/")
    if provider == "ragflow":
        for suffix in ("/api/v1", "/api"):
            if value.endswith(suffix):
                value = value[: -len(suffix)]
        return [value]
    if provider == "dify":
        return [value] if value.endswith("/v1") else [f"{value}/v1", value]
    if provider == "weknora":
        if "/mcp/" in value:
            return [value]
        return [value] if value.endswith("/api/v1") else [f"{value}/api/v1", value]
    return [value]


def _probe_order(base: str) -> tuple[str, ...]:
    """根据用户填写的路径猜一个优先顺序，减少无谓探测。"""
    value = (base or "").rstrip("/")
    if "/mcp/" in value:
        return ("weknora",)
    if value.endswith("/api/v1"):
        return ("weknora", "ragflow", "dify")
    if value.endswith("/v1"):
        return ("dify", "weknora", "ragflow")
    return ("ragflow", "dify", "weknora")


def _detect(base: str, key: str, timeout: float) -> tuple[str, str, list[dict]]:
    """依次探测各服务商，返回 (provider, 实际可用的 base_url, 数据集列表)。"""
    errors: list[str] = []
    probe_timeout = max(3.0, min(timeout, 10.0))
    for provider in _probe_order(base):
        for candidate in _candidate_bases(provider, base):
            try:
                rows = _ADAPTERS[provider][0](None, candidate, key, probe_timeout)
            except KnowledgeBaseError as exc:
                errors.append(str(exc))
                continue
            return provider, candidate, rows
    detail = errors[0] if errors else "未知错误"
    raise KnowledgeBaseError(
        "无法识别知识库服务商，请检查服务地址与 API Key；"
        f"也可手动指定服务商后重试（首个错误：{detail}）"
    )


# ---------------------------------------------------------------- 对外接口
def _connection(cfg: Any) -> tuple[str, str, str, float]:
    """校验并返回 (provider, base_url, api_key, timeout)；provider 可为 auto。"""
    provider = str(_val(cfg, "provider", AUTO_PROVIDER) or AUTO_PROVIDER).strip().lower()
    if provider != AUTO_PROVIDER and provider not in _ADAPTERS:
        raise KnowledgeBaseError(f"不支持的知识库服务商: {provider}")
    base = normalize_base_url(str(_val(cfg, "base_url", "") or ""))
    key = str(_val(cfg, "api_key", "") or "").strip()
    if not base:
        raise KnowledgeBaseError("尚未配置知识库服务地址（Base URL）")
    if not key:
        raise KnowledgeBaseError("尚未配置知识库 API Key")
    try:
        timeout = float(_val(cfg, "timeout_s", 20) or 20)
    except (TypeError, ValueError):
        timeout = 20.0
    return provider, base, key, max(3.0, min(timeout, 120.0))


def resolve_datasets(cfg: Any) -> tuple[str, str, list[dict[str, Any]]]:
    """列出知识库并返回 (provider, 实际 base_url, 数据集)，auto 时自动识别。"""
    provider, base, key, timeout = _connection(cfg)
    if provider == AUTO_PROVIDER:
        return _detect(base, key, timeout)
    return provider, base, _ADAPTERS[provider][0](cfg, base, key, timeout)


def list_datasets(cfg: Any) -> list[dict[str, Any]]:
    """列出当前凭证可见的知识库/数据集。"""
    return resolve_datasets(cfg)[2]


def search(
    cfg: Any,
    question: str,
    *,
    top_k: int | None = None,
    score_threshold: float | None = None,
) -> list[dict[str, Any]]:
    """按自然语言问题检索知识库，返回统一结构的命中片段。"""
    provider, base, key, timeout = _connection(cfg)
    if provider == AUTO_PROVIDER:
        provider, base, _datasets = _detect(base, key, timeout)
    dataset_id = str(_val(cfg, "dataset_id", "") or "").strip()
    if not dataset_id:
        raise KnowledgeBaseError("尚未选择知识库，请先在设置 → 能力集成 → 知识库对接中拉取并保存")
    text = (question or "").strip()
    if not text:
        raise KnowledgeBaseError("检索问题不能为空")
    try:
        limit = int(top_k if top_k is not None else (_val(cfg, "top_k", 5) or 5))
    except (TypeError, ValueError):
        limit = 5
    limit = max(1, min(limit, 20))
    try:
        threshold = float(
            score_threshold if score_threshold is not None else (_val(cfg, "score_threshold", 0.0) or 0.0)
        )
    except (TypeError, ValueError):
        threshold = 0.0
    threshold = max(0.0, min(threshold, 1.0))

    hits = _ADAPTERS[provider][1](cfg, base, key, dataset_id, text, limit, threshold, timeout)
    dataset_name = str(_val(cfg, "dataset_name", "") or "")
    normalized: list[dict[str, Any]] = []
    for hit in hits:
        content = str(hit.get("content") or "").strip()
        if not content:
            continue
        score = hit.get("score")
        try:
            score_value = round(float(score), 4) if score is not None else None
        except (TypeError, ValueError):
            score_value = None
        if threshold > 0 and score_value is not None and score_value < threshold:
            continue
        source = str(hit.get("source") or "").strip()
        dataset = str(hit.get("dataset") or dataset_name or dataset_id).strip()
        normalized.append(
            {
                "content": content,
                "score": score_value,
                "source": source,
                "dataset": dataset,
                # 统一来源标记：无论哪种适配器，都带上「知识库 + 文档」来源
                "citation": f"知识库：{dataset}｜文档：{source or '未命名文档'}",
            }
        )
    normalized.sort(key=lambda item: item["score"] if item["score"] is not None else -1, reverse=True)
    return normalized[:limit]


def config_brief(cfg: Any) -> dict[str, Any]:
    """给设置页 / 模型工具用的脱敏配置摘要。"""
    provider = str(_val(cfg, "provider", AUTO_PROVIDER) or AUTO_PROVIDER)
    label = "自动识别" if provider == AUTO_PROVIDER else _label(provider)
    base = str(_val(cfg, "base_url", "") or "")
    dataset_id = str(_val(cfg, "dataset_id", "") or "")
    key = str(_val(cfg, "api_key", "") or "")
    try:
        top_k = int(_val(cfg, "top_k", 5) or 5)
    except (TypeError, ValueError):
        top_k = 5
    try:
        threshold = float(_val(cfg, "score_threshold", 0.0) or 0.0)
    except (TypeError, ValueError):
        threshold = 0.0
    return {
        "enabled": bool(_val(cfg, "enabled", False)),
        "provider": provider,
        "provider_label": label,
        "base_url": base,
        "dataset_id": dataset_id,
        "dataset_name": str(_val(cfg, "dataset_name", "") or ""),
        "top_k": top_k,
        "score_threshold": round(threshold, 2),
        "has_api_key": bool(key),
        "configured": bool(base and key and dataset_id),
    }


def test_connection(
    cfg: Any,
    *,
    question: str = "",
    dataset_id: str | None = None,
    top_k: int | None = None,
    score_threshold: float | None = None,
) -> dict[str, Any]:
    """连通性 + 样例检索测试，返回数据集列表与命中片段。"""
    started = time.time()
    provider, base, key, timeout = _connection(cfg)
    if provider == AUTO_PROVIDER:
        provider, base, datasets = _detect(base, key, timeout)
    else:
        datasets = _ADAPTERS[provider][0](cfg, base, key, timeout)
    used_id = str(dataset_id or _val(cfg, "dataset_id", "") or "").strip()
    if not used_id and datasets:
        used_id = datasets[0]["id"]
    used_name = next((row["name"] for row in datasets if row["id"] == used_id), "")
    if not used_name:
        used_name = str(_val(cfg, "dataset_name", "") or "")

    hits: list[dict[str, Any]] = []
    warning = ""
    if not datasets:
        warning = "连接成功，但该凭证下没有可见的知识库"
    elif not used_id:
        warning = "连接成功，请选择要检索的知识库"
    elif not (question or "").strip():
        warning = "连接成功；填写测试问题后可验证检索效果"
    else:
        probe = {
            "provider": provider,
            "base_url": base,
            "api_key": key,
            "dataset_id": used_id,
            "dataset_name": used_name,
            "top_k": top_k or _val(cfg, "top_k", 5) or 5,
            "score_threshold": (
                score_threshold if score_threshold is not None else _val(cfg, "score_threshold", 0.0) or 0.0
            ),
            "timeout_s": timeout,
        }
        try:
            hits = search(probe, question, top_k=top_k, score_threshold=score_threshold)
            if not hits:
                warning = "检索成功但未命中内容，可尝试换一个测试问题或降低相似度阈值"
        except KnowledgeBaseError as exc:
            warning = f"连接成功，但样例检索失败：{exc}"

    return {
        "ok": True,
        "provider": provider,
        "provider_label": _label(provider),
        "latency_ms": int((time.time() - started) * 1000),
        "datasets": datasets,
        "dataset_count": len(datasets),
        "dataset_id": used_id,
        "dataset_name": used_name,
        "sample_question": (question or "").strip(),
        "hits": hits,
        "warning": warning,
    }
