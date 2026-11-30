"""部署后冒烟脚本：对运行中的平台做端到端验证。

用法：python scripts/smoke.py [--base http://localhost:8000]
覆盖：健康检查 → 注册平台自身为 MCP 客户端 → 工具发现 →
      会话 → 聊天（SSE 流式）→ MCP 工具桥真实调用 → 轨迹回放
"""
from __future__ import annotations

import argparse
import json
import sys

import httpx


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://localhost:8000")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="admin123")
    args = parser.parse_args()
    c = httpx.Client(base_url=args.base, timeout=30)

    # 0. 登录获取令牌（平台已启用认证）
    r = c.post("/api/auth/login", json={"username": args.username, "password": args.password})
    assert r.status_code == 200, r.text
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    print("[0] login ok")

    # 1. 健康检查
    health = c.get("/api/health").json()
    print(f"[1] health: {health}")
    assert health["status"] == "ok"

    # 2. 注册平台自身 MCP Server 为客户端（幂等：已存在则复用）
    servers = c.get("/api/mcp/servers").json()
    if not any(s["name"] == "platform" for s in servers):
        r = c.post(
            "/api/mcp/servers",
            json={
                "name": "platform",
                "transport": "streamable-http",
                "url": f"{args.base}/platform/mcp",
            },
        )
        assert r.status_code == 201, r.text
    print("[2] platform MCP server registered")

    # 3. 工具发现
    body = c.get("/api/mcp/tools").json()
    assert not body["errors"], body["errors"]
    tool_names = [t["full_name"] for t in body["tools"]]
    print(f"[3] discovered tools: {tool_names}")
    assert "mcp__platform__platform_info" in tool_names

    # 4. 聊天 + SSE + MCP 工具桥
    # 平台按 Preset 白名单下发 MCP 工具：构造绑定 platform MCP 的 Preset，
    # 避免依赖用户默认 Preset 的配置（幂等：同名则复用并确保白名单含 platform）
    platform_id = next(s["id"] for s in servers if s["name"] == "platform")
    presets = c.get("/api/presets").json()
    preset = next((p for p in presets if p["name"] == "冒烟测试"), None)
    if preset is None:
        preset = c.post(
            "/api/presets",
            json={
                "name": "冒烟测试",
                "description": "smoke.py 专用：启用 platform MCP 验证工具桥",
                "system_prompt": "你是测试 Agent，按指令直接调用给定工具。",
                "mode": "standard",
                "mcp_server_ids": [platform_id],
                "plugin_ids": [],
            },
        ).json()
    elif platform_id not in (preset.get("mcp_server_ids") or []):
        preset = c.put(
            f"/api/presets/{preset['id']}",
            json={**preset, "mcp_server_ids": [platform_id]},
        ).json()
    sid = c.post(
        "/api/sessions", json={"title": "冒烟测试", "preset_id": preset["id"]}
    ).json()["id"]
    run = c.post(
        f"/api/chat/sessions/{sid}/runs",
        data={"text": "请调用 mcp__platform__platform_info"},
    ).json()
    tool_ok = False
    token = c.headers["Authorization"].split()[1]
    with c.stream(
        "GET", f"/api/chat/sessions/{sid}/runs/{run['run_id']}/stream?token={token}"
    ) as resp:
        for line in resp.iter_lines():
            if not line.startswith("data: "):
                continue
            event = json.loads(line[6:])
            if event["event_type"] == "tool/result":
                payload = event["payload"]
                # 本地运行时 payload 为 {is_error}；SDK 运行时轨迹为
                # {data: {message: {isError}}}，两种形状都做兼容判定
                if "is_error" in payload:
                    is_error = payload["is_error"]
                else:
                    is_error = bool(
                        (payload.get("data") or {}).get("message", {}).get("isError")
                    )
                tool_ok = not is_error
                print(f"[4] tool/result is_error={is_error}")
            if event["event_type"] in ("run/end", "error"):
                break
    assert tool_ok, "MCP 工具桥调用失败"

    # 5. 轨迹回放
    traces = c.get(f"/api/traces/sessions/{sid}").json()
    types = [t["event_type"] for t in traces]
    assert "tool/call" in types and "tool/result" in types
    print(f"[5] trace events persisted: {len(traces)}")

    print("SMOKE OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
