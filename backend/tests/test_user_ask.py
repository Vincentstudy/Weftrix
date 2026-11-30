"""ask_user 提问 → 前端回答 → 运行继续 的闭环测试。"""
from __future__ import annotations

import asyncio

from app.core import user_ask


def test_answer_ask_endpoint(client):
    """回答接口回填后，等待中的运行拿到用户答案。"""

    async def scenario():
        ask_id, _ = user_ask.create_ask()
        waiter = asyncio.create_task(user_ask.wait_for_answer(ask_id, timeout=5))
        await asyncio.sleep(0.05)
        resp = await asyncio.to_thread(
            client.post, f"/api/chat/asks/{ask_id}/answer", json={"answer": "report.md"}
        )
        return resp, await waiter

    resp, answer = asyncio.run(scenario())
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"ok": True}
    assert answer == "report.md"
    assert user_ask.pending_count() == 0


def test_skip_ask_returns_empty_answer(client):
    """answer 为空表示跳过，运行收到空字符串。"""

    async def scenario():
        ask_id, _ = user_ask.create_ask()
        waiter = asyncio.create_task(user_ask.wait_for_answer(ask_id, timeout=5))
        await asyncio.sleep(0.05)
        resp = await asyncio.to_thread(
            client.post, f"/api/chat/asks/{ask_id}/answer", json={"answer": ""}
        )
        return resp, await waiter

    resp, answer = asyncio.run(scenario())
    assert resp.status_code == 200
    assert answer == ""


def test_ask_timeout_and_unknown(client):
    """超时等待返回 None；回答不存在 / 已结束的提问返回 404。"""

    async def timed_out():
        ask_id, _ = user_ask.create_ask()
        return await user_ask.wait_for_answer(ask_id, timeout=0.05)

    assert asyncio.run(timed_out()) is None
    assert user_ask.pending_count() == 0

    resp = client.post("/api/chat/asks/not-exists/answer", json={"answer": "x"})
    assert resp.status_code == 404
    assert "提问不存在" in resp.json()["detail"]
