"""代码块运行接口：鉴权、编程模式限制、真实执行与错误输出。"""
from __future__ import annotations


def _coding_preset_id(client) -> str:
    presets = client.get("/api/presets", params={"mode": "coding"}).json()
    assert presets, "缺少编程模式预设"
    return presets[0]["id"]


def _create_coding_session(client, title: str = "代码运行测试") -> str:
    resp = client.post("/api/sessions", json={"title": title, "preset_id": _coding_preset_id(client)})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _run(client, session_id: str, language: str, code: str, timeout: int | None = None):
    payload: dict = {"language": language, "code": code}
    if timeout is not None:
        payload["timeout"] = timeout
    return client.post(f"/api/chat/sessions/{session_id}/run-code", json=payload)


def test_run_code_only_in_coding_mode(client):
    session = client.post("/api/sessions", json={"title": "标准会话"}).json()
    resp = _run(client, session["id"], "python", "print(1)")
    assert resp.status_code == 403, resp.text
    assert "编程模式" in resp.json()["detail"]


def test_run_python_code_returns_output(client):
    session_id = _create_coding_session(client)
    resp = _run(client, session_id, "python", "print('代码运行 OK')\nprint(2 + 3)")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["exit_code"] == 0
    assert "代码运行 OK" in body["stdout"]
    assert "5" in body["stdout"]
    assert body["timed_out"] is False
    assert body["duration_ms"] >= 0
    assert body["language"] == "python"


def test_run_code_reports_nonzero_exit(client):
    session_id = _create_coding_session(client)
    resp = _run(client, session_id, "py", "import sys\nsys.exit(3)")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is False
    assert body["exit_code"] == 3


def test_run_code_rejects_unsupported_language(client):
    session_id = _create_coding_session(client)
    resp = _run(client, session_id, "brainfuck", "+++")
    assert resp.status_code == 400, resp.text
    assert "不支持" in resp.json()["detail"]


def test_run_code_rejects_empty_code(client):
    session_id = _create_coding_session(client)
    resp = _run(client, session_id, "python", "   ")
    assert resp.status_code == 400, resp.text


def test_run_code_requires_auth(base_url):
    import httpx

    with httpx.Client(base_url=base_url) as anon:
        resp = anon.post(
            "/api/chat/sessions/whatever/run-code",
            json={"language": "python", "code": "print(1)"},
        )
        assert resp.status_code == 401
