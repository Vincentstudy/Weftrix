"""会话归档自动维护：配置读写 / 预览 / 立即执行。

验证点：
- 默认配置：enabled=False、阈值 7 天
- 配置可改、可持久化
- 预览接口返回未归档 + 已归档会话，且每个会话带 last_message_at / inactive_days / will_archive
- 立即执行会把超过阈值的未归档会话归档（按最后消息时间判断）
- 已归档的会话不会被重复归档
- 没有消息的会话按 created_at 计算活跃度

注意：测试之间共享 DB（session-scoped client），本文件内造的会话在每次测试结束时必须清理，
避免污染其他测试对「已归档/未归档列表」的断言。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest


def _create_session(client, title: str) -> str:
    resp = client.post("/api/sessions", json={"title": title})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _post_message(client, session_id: str, role: str = "user") -> None:
    """直接通过数据库造消息：不调用 LLM，只需要 messages 表里有一行记录。

    这里走 admin API 没有暴露消息创建接口，所以用底层的 SQLite 写；
    但更简单的方式是直接用 run auto-archive 的逻辑判断 created_at。
    我们改走 ORM：直接通过测试进程内的 SessionLocal。
    """
    from app.database import SessionLocal
    from app.models import Message

    db = SessionLocal()
    try:
        db.add(
            Message(
                session_id=session_id,
                role=role,
                content_blocks=[{"type": "text", "text": "test"}],
            )
        )
        db.commit()
    finally:
        db.close()


def _update_message_time(session_id: str, days_ago: int) -> None:
    """把某会话所有消息的时间改成 N 天前。"""
    from app.database import SessionLocal
    from app.models import Message

    db = SessionLocal()
    try:
        target = datetime.now(timezone.utc) - timedelta(days=days_ago)
        db.query(Message).filter(Message.session_id == session_id).update(
            {Message.created_at: target}, synchronize_session=False
        )
        db.commit()
    finally:
        db.close()


def _update_session_created(session_id: str, days_ago: int) -> None:
    """把某会话的 created_at 改成 N 天前（用于无消息的会话）。"""
    from app.database import SessionLocal
    from app.models import ChatSession

    db = SessionLocal()
    try:
        target = datetime.now(timezone.utc) - timedelta(days=days_ago)
        db.query(ChatSession).filter(ChatSession.id == session_id).update(
            {ChatSession.created_at: target}, synchronize_session=False
        )
        db.commit()
    finally:
        db.close()


@pytest.fixture
def cleanup_sessions(client):
    """每个测试前后清空所有会话并重置归档配置，避免污染其他测试文件对会话列表的断言。"""

    def _reset():
        from app.database import SessionLocal
        from app.models import ArchiveSetting, ChatSession

        db = SessionLocal()
        try:
            db.query(ChatSession).delete(synchronize_session=False)
            cfg = db.get(ArchiveSetting, "default")
            if cfg is not None:
                cfg.enabled = False
                cfg.inactive_days_threshold = 7
            db.commit()
        finally:
            db.close()

    _reset()
    yield
    _reset()


def test_archive_config_default_and_update(client, cleanup_sessions):
    r = client.get("/api/sessions/archive-config")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["enabled"] is False
    assert body["inactive_days_threshold"] == 7

    r = client.put(
        "/api/sessions/archive-config",
        json={"enabled": True, "inactive_days_threshold": 14},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["enabled"] is True
    assert body["inactive_days_threshold"] == 14

    # 再读一次确认持久化
    r = client.get("/api/sessions/archive-config")
    assert r.json()["inactive_days_threshold"] == 14


def test_archive_preview_marks_will_archive(client, cleanup_sessions):
    # 准备：一个活跃会话（0 天前）、一个老旧会话（30 天前）、一个无消息的老旧会话
    active_id = _create_session(client, "active-session")
    old_id = _create_session(client, "old-session")
    no_msg_id = _create_session(client, "no-msg-session")

    _post_message(client, active_id)
    _post_message(client, old_id)
    _update_message_time(old_id, days_ago=30)
    _update_session_created(no_msg_id, days_ago=20)

    # 阈值 7 天
    r = client.get("/api/sessions/archive-preview?threshold=7")
    assert r.status_code == 200, r.text
    items = {it["id"]: it for it in r.json()}

    assert items[active_id]["will_archive"] is False
    assert items[active_id]["inactive_days"] == 0
    assert items[old_id]["will_archive"] is True
    assert items[old_id]["inactive_days"] >= 29  # 临界，允许 1 秒误差
    assert items[no_msg_id]["will_archive"] is True
    assert items[no_msg_id]["last_message_at"] is None
    assert items[no_msg_id]["inactive_days"] >= 19


def test_archive_run_archives_only_inactive(client, cleanup_sessions):
    active_id = _create_session(client, "active2")
    old_id = _create_session(client, "old2")
    already_archived_id = _create_session(client, "already-archived")

    _post_message(client, active_id)
    _post_message(client, old_id)
    _post_message(client, already_archived_id)
    _update_message_time(old_id, days_ago=10)
    _update_message_time(already_archived_id, days_ago=10)

    # 手动把 already_archived_id 归档
    r = client.patch(f"/api/sessions/{already_archived_id}", json={"archived": True})
    assert r.status_code == 200, r.text

    # 立即执行：阈值 7
    r = client.post("/api/sessions/archive-run", json={"enabled": True, "inactive_days_threshold": 7})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["threshold_days"] == 7
    assert body["archived_count"] >= 1
    assert old_id in body["archived_ids"]
    assert active_id not in body["archived_ids"]
    assert already_archived_id not in body["archived_ids"]  # 已归档的不会被重复处理

    # 验证 old_id 已归档
    r = client.get(f"/api/sessions/{old_id}")
    assert r.json()["archived"] is True
    assert r.json()["archived_at"] is not None

    # 验证 active_id 仍未归档
    r = client.get(f"/api/sessions/{active_id}")
    assert r.json()["archived"] is False


def test_archive_run_respects_stored_config_when_no_body(client, cleanup_sessions):
    # 先把库里配置改成 enabled=True 阈值 3
    r = client.put(
        "/api/sessions/archive-config",
        json={"enabled": True, "inactive_days_threshold": 3},
    )
    assert r.status_code == 200

    # 准备：4 天前的会话
    old_id = _create_session(client, "old3")
    _post_message(client, old_id)
    _update_message_time(old_id, days_ago=4)

    # 不传 body 直接执行 → 应该用库存的阈值 3
    r = client.post("/api/sessions/archive-run")
    assert r.status_code == 200
    body = r.json()
    assert body["threshold_days"] == 3
    assert old_id in body["archived_ids"]
