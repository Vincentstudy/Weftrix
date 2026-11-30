"""真实模型端到端验证脚本（登录 → 配置模型 → 测试连接 → 真实对话）。

凭据通过环境变量传入，请勿写入源码。用法：
  AIOPS_VERIFY_MODEL_BASE_URL=https://api.example.com/v1 \
  AIOPS_VERIFY_MODEL=your-model \
  AIOPS_VERIFY_MODEL_API_KEY=sk-xxx \
  python scripts/verify_real_model.py
"""
from __future__ import annotations

import json
import os

import httpx

BASE = os.environ.get("AIOPS_VERIFY_BASE", "http://localhost:8000")
MODEL_CFG = {
    "name": os.environ.get("AIOPS_VERIFY_MODEL_NAME", "verify-model"),
    "provider": "custom",
    "model": os.environ.get("AIOPS_VERIFY_MODEL", "your-model-name"),
    "base_url": os.environ.get("AIOPS_VERIFY_MODEL_BASE_URL", "https://api.example.com/v1"),
    "api_key": os.environ.get("AIOPS_VERIFY_MODEL_API_KEY", ""),
}


def main() -> None:
    if not MODEL_CFG["api_key"]:
        raise SystemExit(
            "请先设置 AIOPS_VERIFY_MODEL_BASE_URL / AIOPS_VERIFY_MODEL / "
            "AIOPS_VERIFY_MODEL_API_KEY 环境变量"
        )
    c = httpx.Client(base_url=BASE, timeout=120)

    # 1. 未登录必须 401
    assert c.get("/api/models").status_code == 401
    print("[1] 未登录访问 /api/models → 401 ✓")

    # 2. 登录
    r = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 200, r.text
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    print("[2] 登录成功，令牌已获取 ✓")

    # 3. 创建（或复用）qwen3.8-27b 模型配置
    models = c.get("/api/models").json()
    existing = next((m for m in models if m["name"] == MODEL_CFG["name"]), None)
    if existing:
        cfg = existing
    else:
        r = c.post("/api/models", json=MODEL_CFG)
        assert r.status_code == 201, r.text
        cfg = r.json()
    print(f"[3] 模型配置就绪: {cfg['name']} ({cfg['model']}) ✓")

    # 4. 测试连接（真实调用 /v1/models）
    r = c.post(f"/api/models/{cfg['id']}/test")
    probe = r.json()
    print(f"[4] 测试连接: ok={probe['ok']} latency={probe['latency_ms']}ms detail={probe['detail']}")
    assert probe["ok"], probe

    # 5. 激活该配置
    c.post(f"/api/models/{cfg['id']}/activate")
    print("[5] 已设为默认模型 ✓")

    # 6. 真实对话（SSE 流式）
    sid = c.post("/api/sessions", json={"title": "真实模型验证"}).json()["id"]
    run = c.post(
        f"/api/chat/sessions/{sid}/runs",
        data={"text": "用一句话介绍你自己，并告诉我你是哪个模型。"},
    ).json()
    final = ""
    finish = None
    with c.stream("GET", f"/api/chat/sessions/{sid}/runs/{run['run_id']}/stream?token={c.headers['Authorization'].split()[1]}") as resp:
        for line in resp.iter_lines():
            if not line.startswith("data: "):
                continue
            event = json.loads(line[6:])
            if event["event_type"] == "run/end":
                final = event["payload"]["final_response"]
                finish = event["payload"]["finish_reason"]
                break
    print(f"[6] 真实对话完成 finish={finish}")
    print(f"    模型回复: {final[:300]}")
    assert finish == "stop" or finish == "completed", finish
    assert len(final) > 10, "回复为空，LLM 直调失败"

    # 7. 轨迹持久化确认
    traces = c.get(f"/api/traces/sessions/{sid}").json()
    types = {t["event_type"] for t in traces}
    assert {"run/start", "turn/start", "message/delta", "turn/end", "run/end"} <= types
    print(f"[7] 轨迹事件 {len(traces)} 条已持久化 ✓")

    print("\nREAL MODEL VERIFY OK")


if __name__ == "__main__":
    main()
