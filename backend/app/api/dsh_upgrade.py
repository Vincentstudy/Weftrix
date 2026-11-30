"""dsh 一键升级 API：版本检查、升级执行与实时日志。

升级动作会执行 npm / pip 命令并可能重启 DSH Web GUI，因此归属于
plugins.manage 权限（见 rbac._PATH_RULES）。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..core import dsh_upgrade
from ..schemas import DshUpgradeIn

router = APIRouter(prefix="/api/dsh-upgrade", tags=["dsh-upgrade"])


@router.get("/status")
def upgrade_status() -> dict:
    """升级面板快照：本地版本、缓存的最新版本、适配层能力矩阵与任务状态。"""
    return dsh_upgrade.snapshot()


@router.post("/check")
async def check_updates() -> dict:
    """强制刷新 npm / PyPI 最新版本（忽略缓存）。"""
    await dsh_upgrade.latest_versions(refresh=True)
    return dsh_upgrade.snapshot()


@router.post("/start")
async def start_upgrade(body: DshUpgradeIn | None = None) -> dict:
    """一键升级（后台执行）；已有任务进行中返回 409。"""
    payload = body or DshUpgradeIn()
    try:
        return await dsh_upgrade.start(payload.components, force=payload.force)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/rollback")
async def rollback_upgrade(body: DshUpgradeIn | None = None) -> dict:
    """一键回滚到最近一次升级前的版本；无回滚点或版本一致时返回 4xx。"""
    payload = body or DshUpgradeIn()
    try:
        return await dsh_upgrade.rollback(payload.components, force=payload.force)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/log")
def upgrade_log(offset: int = 0) -> dict:
    """增量读取升级日志，offset 为已读取的行数。"""
    return dsh_upgrade.log_since(offset)
