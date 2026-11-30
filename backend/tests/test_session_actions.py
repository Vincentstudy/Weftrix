"""会话列表操作：置顶排序、重命名、归档、删除。"""
from __future__ import annotations


def _create(client, title: str) -> dict:
    resp = client.post("/api/sessions", json={"title": title})
    assert resp.status_code == 201, resp.text
    return resp.json()


def _ids(client) -> list[str]:
    return [item["id"] for item in client.get("/api/sessions").json()]


def test_pin_rename_and_delete(client):
    older = _create(client, "会话操作-旧会话")
    newer = _create(client, "会话操作-新会话")

    # 默认按创建时间倒序：新会话在前
    ids = _ids(client)
    assert ids.index(newer["id"]) < ids.index(older["id"])

    # 置顶旧会话后，它排到最前
    resp = client.patch(f"/api/sessions/{older['id']}", json={"pinned": True})
    assert resp.status_code == 200, resp.text
    assert resp.json()["pinned"] is True
    assert _ids(client)[0] == older["id"]

    # 重命名
    resp = client.patch(f"/api/sessions/{older['id']}", json={"title": "已重命名"})
    assert resp.status_code == 200
    assert resp.json()["title"] == "已重命名"

    # 取消置顶后回到创建时间序
    resp = client.patch(f"/api/sessions/{older['id']}", json={"pinned": False})
    assert resp.json()["pinned"] is False
    ids = _ids(client)
    assert ids.index(newer["id"]) < ids.index(older["id"])

    # 删除
    assert client.delete(f"/api/sessions/{older['id']}").status_code == 204
    assert client.delete(f"/api/sessions/{newer['id']}").status_code == 204


def test_archive_hides_and_restores(client):
    session = _create(client, "待归档会话")
    assert session["id"] in _ids(client)

    # 归档：默认列表不再返回，archived=true 才能查到
    resp = client.patch(f"/api/sessions/{session['id']}", json={"archived": True})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["archived"] is True
    assert data["archived_at"]
    assert session["id"] not in _ids(client)

    archived = client.get("/api/sessions", params={"archived": "true"}).json()
    assert [item["id"] for item in archived] == [session["id"]]

    # 恢复：清空归档时间并回到默认列表
    resp = client.patch(f"/api/sessions/{session['id']}", json={"archived": False})
    assert resp.status_code == 200
    assert resp.json()["archived"] is False
    assert resp.json()["archived_at"] is None
    assert session["id"] in _ids(client)
    assert session["id"] not in [item["id"] for item in client.get("/api/sessions", params={"archived": "true"}).json()]

    assert client.delete(f"/api/sessions/{session['id']}").status_code == 204
