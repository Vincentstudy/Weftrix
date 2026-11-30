"""模型连接探测：按 OpenAI 兼容协议测试 provider/base_url/api_key/model 可用性。

策略：先 GET {base}/models（轻量），失败再退到最小 chat/completions；
返回 {ok, latency_ms, detail}，绝不抛异常——失败也是有效探测结果。
"""
from __future__ import annotations

import time
from typing import Any

import httpx

DEFAULT_BASE_URLS = {"deepseek-official": "https://api.deepseek.com/v1"}


async def probe_model_config(
    provider: str,
    model: str,
    base_url: str | None,
    api_key: str | None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    base = (base_url or DEFAULT_BASE_URLS.get(provider) or "").rstrip("/")
    if not base:
        return {"ok": False, "latency_ms": 0, "detail": f"provider {provider} 缺少 base_url"}
    if not api_key:
        return {"ok": False, "latency_ms": 0, "detail": "缺少 api_key"}

    headers = {"Authorization": f"Bearer {api_key}"}
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(f"{base}/models", headers=headers)
            latency = int((time.perf_counter() - started) * 1000)
            if resp.status_code == 200:
                data = resp.json()
                ids = [m.get("id") for m in data.get("data", [])]
                found = model in ids
                return {
                    "ok": True,
                    "latency_ms": latency,
                    "detail": f"连接成功；模型 {model} {'在列表中' if found else '未在列表（仍可能可用）'}",
                    "models": ids[:20],
                    "model_found": found,
                }
            # /models 不支持时退到最小对话请求
            resp2 = await client.post(
                f"{base}/chat/completions",
                headers=headers,
                json={"model": model, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1},
            )
            latency = int((time.perf_counter() - started) * 1000)
            if resp2.status_code == 200:
                return {"ok": True, "latency_ms": latency, "detail": "chat/completions 可用"}
            return {
                "ok": False,
                "latency_ms": latency,
                "detail": f"HTTP {resp2.status_code}: {resp2.text[:200]}",
            }
    except Exception as exc:
        latency = int((time.perf_counter() - started) * 1000)
        return {"ok": False, "latency_ms": latency, "detail": f"{type(exc).__name__}: {exc}"}
