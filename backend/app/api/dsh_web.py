"""DSH Web GUI API：托管官方 Web GUI 的启动 / 停止 / 状态。

平台插件市场中的多数插件是 dsh.client 客户端扩展，只在 DSH 官方 Web GUI 中渲染。
该接口保留官方加载机制（profile 组合包 → cordis patch → 客户端注入），
启动后返回带 token 的访问地址，前端可直接在新窗口打开。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..core import dsh_web
from ..schemas import DshWebGuiStartIn

router = APIRouter(prefix="/api/dsh-web", tags=["dsh-web"])


@router.get("/status")
def web_gui_status() -> dict:
    """官方 Web GUI 当前状态（含运行端口、带 token 地址、日志尾部）。"""
    return dsh_web.status()


@router.post("/start")
async def start_web_gui(body: DshWebGuiStartIn | None = None) -> dict:
    """启动或重启官方 Web GUI；端口被占用时自动顺延。"""
    payload = body or DshWebGuiStartIn()
    try:
        return await dsh_web.start(payload.port, restart=payload.restart)
    except RuntimeError as exc:  # dsh CLI 缺失等环境问题
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/stop")
async def stop_web_gui() -> dict:
    """停止官方 Web GUI 及其子进程树。"""
    return await dsh_web.stop()
