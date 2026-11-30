"""定时任务：CRUD、暂停/恢复、调度时间计算、调度触发与执行收尾。"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone


def _payload(name: str, **overrides) -> dict:
    payload = {
        "name": name,
        "prompt": "检查订单服务健康状态，只回复 OK",
        "skill_ids": [],
        "schedule_type": "daily",
        "daily_time": "09:00",
        "interval_minutes": 60,
        "enabled": True,
    }
    payload.update(overrides)
    return payload


def test_scheduled_task_crud(client):
    resp = client.post("/api/scheduled-tasks", json=_payload("每日健康巡检"))
    assert resp.status_code == 201, resp.text
    task = resp.json()
    assert task["enabled"] is True
    assert task["next_run_at"], "新建任务应计算下一次执行时间"
    assert task["last_run_at"] is None
    assert task["created_by"] == "admin"

    listed = client.get("/api/scheduled-tasks").json()
    assert any(item["id"] == task["id"] for item in listed)

    # 重名冲突
    conflict = client.post("/api/scheduled-tasks", json=_payload("每日健康巡检"))
    assert conflict.status_code == 409

    # 改为按间隔执行
    updated = client.put(
        f"/api/scheduled-tasks/{task['id']}",
        json=_payload("每日健康巡检（改）", schedule_type="interval", interval_minutes=30),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["schedule_type"] == "interval"
    assert updated.json()["interval_minutes"] == 30
    assert updated.json()["next_run_at"]

    # 暂停：清空下次执行；恢复：重新计算
    paused = client.post(f"/api/scheduled-tasks/{task['id']}/toggle").json()
    assert paused["enabled"] is False
    assert paused["next_run_at"] is None
    resumed = client.post(f"/api/scheduled-tasks/{task['id']}/toggle").json()
    assert resumed["enabled"] is True
    assert resumed["next_run_at"]

    assert client.delete(f"/api/scheduled-tasks/{task['id']}").status_code == 204
    assert client.get(f"/api/scheduled-tasks/{task['id']}").status_code == 404


def test_scheduled_task_once_validation_and_next_run(client):
    # 单次任务未给执行时间：允许保存但无下次执行时间
    resp = client.post(
        "/api/scheduled-tasks", json=_payload("一次性任务", schedule_type="once")
    )
    assert resp.status_code == 201, resp.text
    task = resp.json()
    assert task["next_run_at"] is None

    run_at = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    updated = client.put(
        f"/api/scheduled-tasks/{task['id']}",
        json=_payload("一次性任务", schedule_type="once", run_at=run_at),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["next_run_at"] is not None

    # 无效有效期格式被拒绝
    bad = client.put(
        f"/api/scheduled-tasks/{task['id']}",
        json=_payload("一次性任务", schedule_type="once", valid_until="2026/01/01"),
    )
    assert bad.status_code == 422

    client.delete(f"/api/scheduled-tasks/{task['id']}")


def test_compute_next_run_daily_and_interval():
    from app.core.scheduled_tasks import compute_next_run
    from app.models import ScheduledTask

    now = datetime.now(timezone.utc)

    daily = ScheduledTask(schedule_type="daily", daily_time="09:00")
    daily_next = compute_next_run(daily, now)
    assert daily_next is not None and daily_next > now
    assert daily_next.minute == 0

    interval = ScheduledTask(
        schedule_type="interval", interval_minutes=15, last_run_at=now - timedelta(minutes=5)
    )
    interval_next = compute_next_run(interval, now, after_run=True)
    assert interval_next == now + timedelta(minutes=10)

    once = ScheduledTask(schedule_type="once", run_at=now + timedelta(hours=1))
    assert compute_next_run(once, now) == once.run_at
    assert compute_next_run(once, now, after_run=True) is None


def test_manual_run_records_result(client):
    task = client.post(
        "/api/scheduled-tasks",
        json=_payload("手动运行任务", schedule_type="daily", daily_time="23:59"),
    ).json()

    resp = client.post(f"/api/scheduled-tasks/{task['id']}/run")
    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert result["task_id"] == task["id"]
    assert result["session_id"]
    assert result["status"]

    detail = client.get(f"/api/scheduled-tasks/{task['id']}").json()
    assert detail["last_run_at"] is not None
    assert detail["last_status"] == result["status"]
    assert detail["last_session_id"] == result["session_id"]

    client.delete(f"/api/scheduled-tasks/{task['id']}")


def test_unknown_task_404(client):
    assert client.get("/api/scheduled-tasks/nonexistent").status_code == 404
    assert client.post("/api/scheduled-tasks/nonexistent/run").status_code == 404
    assert client.post("/api/scheduled-tasks/nonexistent/toggle").status_code == 404


def test_invalid_payload_rejected(client):
    # 非法频率类型 / 间隔越界 / 时间格式错误均应在 Schema 层被拒绝
    assert (
        client.post(
            "/api/scheduled-tasks", json=_payload("非法频率", schedule_type="weekly")
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/scheduled-tasks", json=_payload("非法间隔", interval_minutes=0)
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/scheduled-tasks", json=_payload("非法时间", daily_time="9:00")
        ).status_code
        == 422
    )
    assert (
        client.post("/api/scheduled-tasks", json=_payload("")).status_code == 422
    )


def test_update_name_conflict_409(client):
    first = client.post("/api/scheduled-tasks", json=_payload("冲突任务A")).json()
    second = client.post("/api/scheduled-tasks", json=_payload("冲突任务B")).json()

    conflict = client.put(
        f"/api/scheduled-tasks/{second['id']}", json=_payload("冲突任务A")
    )
    assert conflict.status_code == 409

    # 改成自己的名字不应被判定为冲突
    same = client.put(
        f"/api/scheduled-tasks/{second['id']}", json=_payload("冲突任务B")
    )
    assert same.status_code == 200

    client.delete(f"/api/scheduled-tasks/{first['id']}")
    client.delete(f"/api/scheduled-tasks/{second['id']}")


def test_requires_auth(base_url):
    import httpx

    with httpx.Client(base_url=base_url, timeout=10) as anonymous:
        assert anonymous.get("/api/scheduled-tasks").status_code == 401
        assert (
            anonymous.post("/api/scheduled-tasks", json=_payload("匿名任务")).status_code
            == 401
        )


def test_expired_boundary():
    from app.core.scheduled_tasks import _expired
    from app.models import ScheduledTask

    now = datetime.now(timezone.utc)
    today = now.astimezone().date()
    assert _expired(ScheduledTask(valid_until=None), now) is False
    # 当天仍然有效，次日起过期
    assert _expired(ScheduledTask(valid_until=today.isoformat()), now) is False
    assert (
        _expired(ScheduledTask(valid_until=(today - timedelta(days=1)).isoformat()), now)
        is True
    )
    # 非法日期不阻塞调度
    assert _expired(ScheduledTask(valid_until="not-a-date"), now) is False


def test_selected_skills_filters_disabled():
    from app.core.scheduled_tasks import _selected_skills
    from app.database import SessionLocal
    from app.models import Skill, ScheduledTask

    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        enabled = Skill(
            name=f"任务技能-启用-{suffix}", instruction="按步骤执行", enabled=True
        )
        disabled = Skill(
            name=f"任务技能-停用-{suffix}", instruction="不应注入", enabled=False
        )
        db.add_all([enabled, disabled])
        db.flush()
        task = ScheduledTask(
            name=f"技能过滤任务-{suffix}",
            prompt="测试",
            skill_ids=[enabled.id, disabled.id],
            schedule_type="daily",
        )
        db.add(task)
        db.commit()

        picked = _selected_skills(db, task)
        assert [skill.id for skill in picked] == [enabled.id]

        db.delete(task)
        db.delete(enabled)
        db.delete(disabled)
        db.commit()


def test_scheduler_tick_triggers_due_task_once(client, monkeypatch):
    """到期任务应被触发一次，并推进 next_run_at；执行中的任务跳过。"""
    from app.core import scheduled_tasks as module
    from app.database import SessionLocal
    from app.models import ScheduledTask

    task = client.post(
        "/api/scheduled-tasks",
        json=_payload("调度触发任务", schedule_type="interval", interval_minutes=30),
    ).json()

    def make_due(due: bool) -> None:
        with SessionLocal() as db:
            row = db.get(ScheduledTask, task["id"])
            assert row is not None
            row.next_run_at = (
                datetime.now(timezone.utc) - timedelta(seconds=5) if due else None
            )
            db.commit()

    calls: list[str] = []

    async def fake_run(task_id: str) -> dict:
        calls.append(task_id)
        return {"task_id": task_id, "status": "completed"}

    monkeypatch.setattr(module, "run_task", fake_run)
    scheduler = module.ScheduledTaskScheduler()

    async def tick() -> None:
        await scheduler._tick()
        await asyncio.sleep(0.05)

    make_due(True)
    asyncio.run(tick())
    assert calls == [task["id"]]

    with SessionLocal() as db:
        row = db.get(ScheduledTask, task["id"])
        assert row is not None
        assert row.next_run_at is not None
        assert module._utc(row.next_run_at) > datetime.now(timezone.utc)

    # 正在执行的任务不会被重复触发
    calls.clear()
    make_due(True)
    scheduler._active.add(task["id"])
    asyncio.run(tick())
    assert calls == []

    # 未到期的任务不触发
    scheduler._active.clear()
    make_due(False)
    asyncio.run(tick())
    assert calls == []

    client.delete(f"/api/scheduled-tasks/{task['id']}")


def test_scheduler_disables_expired_task(client):
    from app.core.scheduled_tasks import ScheduledTaskScheduler

    yesterday = (datetime.now().astimezone().date() - timedelta(days=1)).isoformat()
    task = client.post(
        "/api/scheduled-tasks",
        json=_payload("过期任务", valid_until=yesterday),
    ).json()
    assert task["enabled"] is True

    asyncio.run(ScheduledTaskScheduler()._tick())

    detail = client.get(f"/api/scheduled-tasks/{task['id']}").json()
    assert detail["enabled"] is False
    assert detail["next_run_at"] is None

    client.delete(f"/api/scheduled-tasks/{task['id']}")


def test_finish_once_pauses_and_records_result():
    """单次任务执行收尾后自动暂停；结果与状态落库。"""
    from app.core.scheduled_tasks import _finish
    from app.database import SessionLocal
    from app.models import ScheduledTask

    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        task = ScheduledTask(
            name=f"单次收尾-{suffix}",
            prompt="测试",
            schedule_type="once",
            run_at=datetime.now(timezone.utc) + timedelta(hours=1),
            next_run_at=datetime.now(timezone.utc) + timedelta(hours=1),
            enabled=True,
        )
        db.add(task)
        db.commit()
        task_id = task.id

    _finish(task_id, "completed", "巡检通过", "")

    with SessionLocal() as db:
        row = db.get(ScheduledTask, task_id)
        assert row is not None
        assert row.enabled is False
        assert row.next_run_at is None
        assert row.last_status == "completed"
        assert row.last_result == "巡检通过"
        db.delete(row)
        db.commit()


def test_finish_interval_advances_and_expiry_pauses():
    """按间隔任务收尾推进下次时间；超过有效期则自动暂停。"""
    from app.core.scheduled_tasks import _finish, _utc
    from app.database import SessionLocal
    from app.models import ScheduledTask

    suffix = uuid.uuid4().hex[:8]
    future_date = (datetime.now().astimezone().date() + timedelta(days=3)).isoformat()
    yesterday = (datetime.now().astimezone().date() - timedelta(days=1)).isoformat()

    with SessionLocal() as db:
        alive = ScheduledTask(
            name=f"间隔收尾-{suffix}",
            prompt="测试",
            schedule_type="interval",
            interval_minutes=10,
            valid_until=future_date,
            enabled=True,
        )
        expired = ScheduledTask(
            name=f"间隔过期-{suffix}",
            prompt="测试",
            schedule_type="interval",
            interval_minutes=10,
            valid_until=yesterday,
            enabled=True,
        )
        db.add_all([alive, expired])
        db.commit()
        alive_id, expired_id = alive.id, expired.id

    _finish(alive_id, "completed", "ok", "")
    _finish(expired_id, "completed", "ok", "")

    with SessionLocal() as db:
        row = db.get(ScheduledTask, alive_id)
        assert row is not None
        assert row.enabled is True
        assert row.next_run_at is not None
        assert _utc(row.next_run_at) > datetime.now(timezone.utc)

        old = db.get(ScheduledTask, expired_id)
        assert old is not None
        assert old.enabled is False
        assert old.next_run_at is None

        db.delete(row)
        db.delete(old)
        db.commit()
