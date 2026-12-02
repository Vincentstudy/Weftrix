"""Weaviate 向量库客户端（HTTP REST）。

只依赖 REST 接口，不引入官方 SDK：
- ``/v1/schema`` 建类（vectorizer=none，向量由平台自行计算）
- ``/v1/batch/objects`` 批量写入 / 按条件删除
- ``/v1/graphql`` 按向量检索

每个知识库对应一个 class（``Kb<kb_id>``），文档切片与问答对都写入其中。
服务不可用时抛出 ``VectorStoreError``，上层退回关键词检索，避免整页不可用。
"""
from __future__ import annotations

import logging
import re
import uuid
from typing import Any

import httpx

from ..config import settings

log = logging.getLogger(__name__)

# 类名必须以大写字母开头，且只允许字母数字下划线
_CLASS_PREFIX = "Kb"

PROPERTIES: list[dict[str, Any]] = [
    {"name": "kb_id", "dataType": ["text"]},
    {"name": "kb_type", "dataType": ["text"]},
    {"name": "doc_id", "dataType": ["text"]},
    {"name": "chunk_id", "dataType": ["text"]},
    {"name": "title", "dataType": ["text"]},
    {"name": "filename", "dataType": ["text"]},
    {"name": "question", "dataType": ["text"]},
    {"name": "content", "dataType": ["text"]},
    {"name": "ordinal", "dataType": ["int"]},
]

# GraphQL 返回字段（顺序与解析无关）
_FIELDS = "kb_id kb_type doc_id chunk_id title filename question content ordinal"


class VectorStoreError(Exception):
    """向量库连接、建类或读写失败。"""


def enabled() -> bool:
    return bool((settings.weaviate_url or "").strip())


def base_url() -> str:
    return (settings.weaviate_url or "").strip().rstrip("/")


def class_name(kb_id: str) -> str:
    """知识库 id → Weaviate 类名（去掉分隔符，保证合法且稳定）。"""
    safe = re.sub(r"[^0-9a-zA-Z]", "", kb_id or "")
    return f"{_CLASS_PREFIX}{safe or 'Default'}"


def object_id(raw: str) -> str:
    """把平台内部的 32 位 id 转成 Weaviate 要求的 UUID 字符串。"""
    value = (raw or "").strip()
    try:
        return str(uuid.UUID(value))
    except (ValueError, AttributeError):
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"aiops-kb:{value}"))


def _headers() -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    key = (settings.weaviate_api_key or "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    return headers


def _timeout() -> httpx.Timeout:
    total = float(getattr(settings, "weaviate_timeout_s", 15) or 15)
    return httpx.Timeout(total, connect=min(3.0, total))


def _client(timeout: httpx.Timeout | None = None) -> httpx.Client:
    """可被测试替换的 httpx 客户端工厂。"""
    return httpx.Client(base_url=base_url(), headers=_headers(), timeout=timeout or _timeout())


def _error_detail(resp: httpx.Response) -> str:
    try:
        payload = resp.json()
        if isinstance(payload, dict):
            error = payload.get("error")
            if isinstance(error, list) and error:
                first = error[0]
                if isinstance(first, dict) and first.get("message"):
                    return str(first["message"])[:300]
            if isinstance(error, dict) and error.get("message"):
                return str(error["message"])[:300]
            if error:
                return str(error)[:300]
    except Exception:  # noqa: BLE001 - 非 JSON 错误体直接截断原文
        pass
    return (resp.text or "")[:300]


def _request(
    method: str,
    path: str,
    *,
    json: Any = None,
    timeout: httpx.Timeout | None = None,
) -> Any:
    if not enabled():
        raise VectorStoreError("未配置向量库地址（AIOPS_WEAVIATE_URL）")
    try:
        with _client(timeout) as client:
            resp = client.request(method, path, json=json)
    except httpx.TimeoutException as exc:
        raise VectorStoreError(f"连接 Weaviate 超时：{base_url()}") from exc
    except httpx.HTTPError as exc:
        raise VectorStoreError(f"无法连接 Weaviate：{exc}") from exc
    if resp.status_code >= 400:
        raise VectorStoreError(f"Weaviate 返回 HTTP {resp.status_code}: {_error_detail(resp)}")
    if resp.status_code == 204 or not (resp.content or b"").strip():
        return None
    try:
        return resp.json()
    except Exception as exc:  # noqa: BLE001
        raise VectorStoreError("Weaviate 返回非 JSON 内容") from exc


def status() -> dict[str, Any]:
    """供设置页展示的连通状态，永不抛异常。"""
    data = {
        "enabled": enabled(),
        "ok": False,
        "url": base_url(),
        "grpc": (settings.weaviate_grpc or "").strip(),
        "message": "",
    }
    if not enabled():
        data["message"] = "未配置向量库地址，切片只做关键词检索"
        return data
    try:
        meta = _request("GET", "/v1/meta", timeout=httpx.Timeout(5.0, connect=2.0)) or {}
        version = str(meta.get("version") or "")
        data["ok"] = True
        data["message"] = f"已连接{f'（v{version}）' if version else ''}"
    except VectorStoreError as exc:
        data["message"] = str(exc)
    except Exception as exc:  # noqa: BLE001 - 状态探测不向上抛错
        data["message"] = f"向量库不可用：{exc}"
    return data


def list_classes() -> list[str]:
    schema = _request("GET", "/v1/schema") or {}
    return [
        str(row.get("class"))
        for row in schema.get("classes", [])
        if isinstance(row, dict) and row.get("class")
    ]


def ensure_class(name: str) -> bool:
    """确保类存在；已存在返回 False，新建返回 True。"""
    if name in list_classes():
        return False
    body = {
        "class": name,
        "description": "LiAgent 平台自有知识库切片（向量由平台计算）",
        "vectorizer": "none",
        "properties": PROPERTIES,
    }
    _request("POST", "/v1/schema", json=body)
    return True


def upsert_objects(name: str, objects: list[dict[str, Any]]) -> int:
    """批量写入对象：每项包含 id / vector / properties，同 id 会覆盖。"""
    if not objects:
        return 0
    ensure_class(name)
    payload = {"objects": [{**row, "class": name} for row in objects]}
    result = _request("POST", "/v1/batch/objects", json=payload)
    failures = 0
    if isinstance(result, list):
        for row in result:
            status = (row or {}).get("result") or {}
            if isinstance(status, dict) and status.get("status") and status["status"] != "SUCCESS":
                failures += 1
                log.warning("Weaviate 写入失败: %s", status.get("errors"))
    if failures:
        raise VectorStoreError(f"Weaviate 写入 {failures} 条向量失败")
    return len(objects)


def delete_objects(name: str, where: dict[str, Any]) -> int:
    """按 where 条件删除对象（例如删除某篇文档的全部切片）。"""
    body = {"match": {"class": name, "where": where}}
    result = _request("DELETE", "/v1/batch/objects", json=body) or {}
    results = result.get("results") if isinstance(result, dict) else None
    if isinstance(results, dict):
        return int(results.get("successful") or 0)
    return 0


def delete_by_doc(name: str, doc_id: str) -> int:
    return delete_objects(
        name, {"path": ["doc_id"], "operator": "Equal", "valueText": str(doc_id)}
    )


def delete_by_kb(name: str, kb_id: str) -> int:
    return delete_objects(
        name, {"path": ["kb_id"], "operator": "Equal", "valueText": str(kb_id)}
    )


def delete_object(name: str, obj_id: str) -> None:
    try:
        _request("DELETE", f"/v1/objects/{name}/{object_id(obj_id)}")
    except VectorStoreError as exc:
        # 对象不存在时 Weaviate 返回 404，不影响业务
        if "HTTP 404" not in str(exc):
            raise


def delete_class(name: str) -> None:
    try:
        _request("DELETE", f"/v1/schema/{name}")
    except VectorStoreError as exc:
        if "HTTP 404" not in str(exc):
            raise


def near_vector(
    name: str,
    vector: list[float],
    limit: int = 5,
    *,
    where: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """按向量检索，返回 properties + similarity（1 - cosine distance）。"""
    if not vector:
        return []
    where_arg = ""
    if where:
        import json as _json

        where_arg = f", where: {_json.dumps(where, ensure_ascii=False)}"
    query = (
        "{ Get { %s(nearVector: {vector: %s}, limit: %d%s) "
        "{ %s _additional { id distance } } } }"
        % (name, repr([round(float(v), 6) for v in vector]), int(limit), where_arg, _FIELDS)
    )
    payload = _request("POST", "/v1/graphql", json={"query": query}) or {}
    errors = payload.get("errors") if isinstance(payload, dict) else None
    if errors:
        message = errors[0].get("message") if isinstance(errors[0], dict) else str(errors[0])
        raise VectorStoreError(f"Weaviate 检索失败：{message}")
    rows = ((payload.get("data") or {}).get("Get") or {}).get(name) or []
    hits: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        additional = row.get("_additional") or {}
        try:
            distance = float(additional.get("distance"))
        except (TypeError, ValueError):
            distance = 1.0
        item = {key: row.get(key) for key in row if key != "_additional"}
        item["similarity"] = max(0.0, min(1.0, 1.0 - distance))
        hits.append(item)
    return hits
