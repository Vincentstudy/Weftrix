"""附件处理：图片转 dsh 内容块，普通附件落盘工作区后以路径引用。

与 dsh 原生能力对齐：
- 图片（png/jpeg/webp/gif）→ 运行时块 {"type": "image", "data": base64, "mimeType": ...}
- 其他附件 → 保存到 workspace/attachments/<session>/，运行时注入 file 块 +
  文本路径引用（真实 SDK 的 agent 可按路径读取文件）
- 所有上传文件同时落盘，消息记录中仅存轻量引用块（path），避免 base64 入库
"""
from __future__ import annotations

import base64
import uuid
from pathlib import Path

from fastapi import UploadFile

from ..config import settings

IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}
MAX_FILE_BYTES = 20 * 1024 * 1024  # 20MB


async def _read_checked(upload: UploadFile) -> bytes:
    raw = await upload.read()
    if not raw:
        raise ValueError(f"文件 {upload.filename} 为空")
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError(f"文件 {upload.filename} 超过 20MB 限制")
    return raw


def _persist(session_id: str, filename: str | None, raw: bytes) -> Path:
    """落盘到 attachments/<session>/，返回绝对路径（防路径穿越）。"""
    safe_name = Path(filename or "unnamed").name
    dest_dir = settings.attachments_dir / session_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{uuid.uuid4().hex[:8]}-{safe_name}"
    dest.write_bytes(raw)
    return dest


async def process_uploads(
    session_id: str,
    text: str,
    images: list[UploadFile],
    attachments: list[UploadFile],
) -> tuple[list[dict], list[dict]]:
    """处理一次聊天的全部输入。

    返回 (runtime_blocks, message_blocks)：
    - runtime_blocks：送给 dsh 运行时的内容块（图片含 base64）
    - message_blocks：入库的轻量引用块（图片/附件只存 path）
    """
    runtime_blocks: list[dict] = []
    message_blocks: list[dict] = []

    if text.strip():
        runtime_blocks.append({"type": "text", "text": text})
        message_blocks.append({"type": "text", "text": text})

    for upload in images:
        raw = await _read_checked(upload)
        mime = (upload.content_type or "image/png").lower()
        dest = _persist(session_id, upload.filename, raw)
        runtime_blocks.append(
            {"type": "image", "data": base64.b64encode(raw).decode("ascii"), "mimeType": mime}
        )
        message_blocks.append(
            {
                "type": "image",
                "name": upload.filename,
                "mimeType": mime,
                "path": f"{session_id}/{dest.name}",  # 相对 attachments 根，前端经 /api/files 访问
            }
        )

    for upload in attachments:
        raw = await _read_checked(upload)
        dest = _persist(session_id, upload.filename, raw)
        runtime_blocks.append(
            {
                "type": "file",
                "name": dest.name,
                "path": str(dest),
                "size": len(raw),
                "mimeType": upload.content_type or "application/octet-stream",
            }
        )
        # 文本路径引用：保证真实 dsh agent 也能感知附件位置
        runtime_blocks.append({"type": "text", "text": f"[附件] {upload.filename}: {dest}"})
        message_blocks.append(
            {"type": "file", "name": upload.filename, "path": f"{session_id}/{dest.name}", "size": len(raw)}
        )

    if not runtime_blocks:
        raise ValueError("空输入：至少需要文本、图片或附件之一")
    return runtime_blocks, message_blocks
