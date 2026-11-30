"""向用户提问并等待回答（前端弹窗输入）。

运行时调用 ask_user 工具时在这里登记一个待回答项：
- 运行时等待对应的 Future；
- 前端弹出输入框，提交后走 ``POST /api/chat/asks/{ask_id}/answer`` 回填；
- 超时未回答则返回 None，由运行时把「未回答」作为工具结果回灌模型。
"""
from __future__ import annotations

import asyncio
import uuid

# 等待用户回答的最长时间（秒）：5 分钟
ASK_TIMEOUT_SECONDS = 300

_pending: dict[str, asyncio.Future[str]] = {}


def create_ask() -> tuple[str, asyncio.Future[str]]:
    """登记一个待回答项，返回 (ask_id, 等待中的 Future)。"""
    ask_id = uuid.uuid4().hex
    future: asyncio.Future[str] = asyncio.get_running_loop().create_future()
    _pending[ask_id] = future
    return ask_id, future


async def wait_for_answer(ask_id: str, timeout: float = ASK_TIMEOUT_SECONDS) -> str | None:
    """等待用户回答；超时返回 None。"""
    future = _pending.get(ask_id)
    if future is None:
        return None
    try:
        return await asyncio.wait_for(future, timeout=timeout)
    except asyncio.TimeoutError:
        return None
    finally:
        _pending.pop(ask_id, None)


def submit_answer(ask_id: str, answer: str) -> bool:
    """回填用户回答；提问不存在或已回答时返回 False。"""
    future = _pending.pop(ask_id, None)
    if future is None or future.done():
        return False
    try:
        # 回答可能来自请求线程 / 不同事件循环，统一投递到等待方所在循环
        future.get_loop().call_soon_threadsafe(_set_result, future, answer)
    except RuntimeError:  # 事件循环已关闭
        return False
    return True


def _set_result(future: asyncio.Future[str], answer: str) -> None:
    if not future.done():
        future.set_result(answer)


def pending_count() -> int:
    return len(_pending)
