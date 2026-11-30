"""技能包上传：zip 解析、附件落盘、非法包校验与导入后运行时生效。"""
from __future__ import annotations

import io
import zipfile


def _zip(files: dict[str, bytes | str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content.encode("utf-8") if isinstance(content, str) else content)
    return buf.getvalue()


def _upload(client, data: bytes, filename: str = "skill.zip"):
    return client.post(
        "/api/skills/import",
        files={"file": (filename, data, "application/zip")},
    )


def _context_for(session_id: str):
    from app.core.runtime_context import build_runtime_context
    from app.database import SessionLocal
    from app.models import ChatSession

    with SessionLocal() as db:
        return build_runtime_context(db, db.get(ChatSession, session_id))


def test_import_skill_md_package(client):
    payload = _zip(
        {
            "ops-skill/SKILL.md": (
                "---\n"
                "name: 变更风险评估包\n"
                "description: 从 SKILL.md 解析的技能\n"
                "---\n"
                "# 变更风险评估\n\n"
                "1. 先列出影响面；\n"
                "2. 给出回滚方案。\n"
            ),
            "ops-skill/scripts/check.sh": "#!/bin/sh\necho ok\n",
        }
    )
    resp = _upload(client, payload, "ops-skill.zip")
    assert resp.status_code == 201, resp.text
    skill = resp.json()
    assert skill["name"] == "变更风险评估包"
    assert skill["description"] == "从 SKILL.md 解析的技能"
    assert skill["source"] == "zip"
    assert skill["package_name"] == "ops-skill.zip"
    assert skill["files"] == ["SKILL.md", "scripts/check.sh"]
    assert "先列出影响面" in skill["instruction"]
    assert "name: 变更风险评估包" not in skill["instruction"]

    # 原始包可下载
    pkg = client.get(f"/api/skills/{skill['id']}/package")
    assert pkg.status_code == 200
    assert pkg.content == payload

    # 删除技能后技能包目录一并清理
    from app.config import settings

    assert (settings.skill_packages_dir / skill["id"]).exists()
    assert client.delete(f"/api/skills/{skill['id']}").status_code == 204
    assert not (settings.skill_packages_dir / skill["id"]).exists()


def test_import_skill_yaml_with_md_body(client):
    payload = _zip(
        {
            "skill.yaml": "name: YAML 元信息技能\ndescription: 指令来自 Markdown 正文\n",
            "guide.md": "# 执行步骤\n\n先检查告警，再定位根因。\n",
            "assets/note.txt": "附件",
        }
    )
    resp = _upload(client, payload)
    assert resp.status_code == 201, resp.text
    skill = resp.json()
    assert skill["name"] == "YAML 元信息技能"
    assert "先检查告警" in skill["instruction"]
    assert skill["files"] == ["skill.yaml", "guide.md", "assets/note.txt"]
    client.delete(f"/api/skills/{skill['id']}")


def test_import_package_rejects_invalid(client):
    # 非 zip
    resp = _upload(client, b"not a zip")
    assert resp.status_code == 400
    assert "zip" in resp.json()["detail"]

    # 没有清单文件
    resp = _upload(client, _zip({"data.txt": "hello"}))
    assert resp.status_code == 400
    assert "SKILL.md" in resp.json()["detail"]

    # 目录穿越
    resp = _upload(client, _zip({"../evil.md": "# evil"}))
    assert resp.status_code == 400
    assert "非法路径" in resp.json()["detail"]

    # 重名 409
    data = _zip({"SKILL.md": "# 重名技能包\n\n指令正文"})
    first = _upload(client, data)
    assert first.status_code == 201, first.text
    second = _upload(client, data)
    assert second.status_code == 409
    client.delete(f"/api/skills/{first.json()['id']}")


def test_imported_skill_takes_effect_when_bound(client):
    marker = "[ZIP-SKILL-PROBE]"
    payload = _zip(
        {
            "SKILL.md": (
                "---\nname: 上传技能生效验证\ndescription: e2e\n---\n"
                f"回答最后一行必须输出 {marker}。\n"
            )
        }
    )
    skill = _upload(client, payload).json()
    preset = client.post(
        "/api/presets",
        json={
            "name": "上传技能绑定预设",
            "description": "",
            "system_prompt": "你是运维助手。",
            "mode": "standard",
            "skill_ids": [skill["id"]],
        },
    )
    assert preset.status_code == 201, preset.text
    session = client.post(
        "/api/sessions",
        json={"title": "上传技能会话", "preset_id": preset.json()["id"]},
    ).json()

    ctx = _context_for(session["id"])
    assert "【技能：上传技能生效验证】" in ctx.system_prompt
    assert marker in ctx.system_prompt

    client.delete(f"/api/skills/{skill['id']}")
    client.delete(f"/api/presets/{preset.json()['id']}")
