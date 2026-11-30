"""内置工具插件化装配与 Preset 迁移测试（AIOPS_TOOL_PLUGIN_GATE）。"""
from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import settings
from app.core.builtin_plugins import (
    BUILTIN_TOOL_GROUP_KEYS,
    audit_preset_plugin_bindings,
    migrate_preset_plugin_ids,
)
from app.core.plugins import assemble_builtin_tool_specs
from app.models import Base, Plugin, Preset


def _session(tmp_path) -> Session:
    engine = create_engine(f"sqlite:///{(tmp_path / 'gate.db').as_posix()}")
    Base.metadata.create_all(engine)
    return Session(engine)


def _add_tool_plugins(db: Session) -> dict[str, Plugin]:
    rows: dict[str, Plugin] = {}
    for key in BUILTIN_TOOL_GROUP_KEYS:
        plugin = Plugin(key=key, name=key, kind="tool", source="builtin", enabled=True)
        db.add(plugin)
        rows[key] = plugin
    db.commit()
    return rows


def _spec_names(specs) -> set[str]:
    return {str((spec.get("function") or {}).get("name") or "") for spec in specs}


def test_gate_off_and_dual_keep_legacy(monkeypatch, tmp_path):
    db = _session(tmp_path)
    _add_tool_plugins(db)
    preset = Preset(name="p-legacy", plugin_ids=[])
    db.add(preset)
    db.commit()

    monkeypatch.setattr(settings, "tool_plugin_gate", "off")
    assert assemble_builtin_tool_specs(db, preset) is None

    monkeypatch.setattr(settings, "tool_plugin_gate", "dual")
    assert assemble_builtin_tool_specs(db, preset) is None


def test_gate_on_respects_plugin_bindings(monkeypatch, tmp_path):
    db = _session(tmp_path)
    rows = _add_tool_plugins(db)
    bound = [rows[key].id for key in BUILTIN_TOOL_GROUP_KEYS if key != "dsh-shell-tools"]
    preset = Preset(name="p-on", plugin_ids=bound)
    db.add(preset)
    db.commit()

    monkeypatch.setattr(settings, "tool_plugin_gate", "on")
    specs = assemble_builtin_tool_specs(db, preset)
    names = _spec_names(specs)

    assert names
    assert not any(name.startswith("shell__") for name in names)
    assert any(name.startswith("fs__") for name in names)
    assert "ask_user" in names


def test_migrate_preset_plugin_ids(tmp_path):
    db = _session(tmp_path)
    rows = _add_tool_plugins(db)
    explicit = Preset(name="p-explicit", plugin_ids=["other-plugin-id"])
    inherit = Preset(name="p-inherit", plugin_ids=None)
    db.add_all([explicit, inherit])
    db.commit()

    result = migrate_preset_plugin_ids(db)
    assert explicit.name in result["updated"]
    assert inherit.name not in result["updated"]
    assert "other-plugin-id" in explicit.plugin_ids
    assert {rows[key].id for key in BUILTIN_TOOL_GROUP_KEYS} <= set(explicit.plugin_ids)
    assert migrate_preset_plugin_ids(db)["updated"] == []


def test_audit_only_warns_when_gate_on(monkeypatch, tmp_path):
    db = _session(tmp_path)
    rows = _add_tool_plugins(db)
    preset = Preset(name="p-missing", plugin_ids=[rows["dsh-shell-tools"].id])
    db.add(preset)
    db.commit()

    monkeypatch.setattr(settings, "tool_plugin_gate", "off")
    assert audit_preset_plugin_bindings(db) == []

    monkeypatch.setattr(settings, "tool_plugin_gate", "on")
    warnings = audit_preset_plugin_bindings(db)
    assert any("p-missing" in warning for warning in warnings)
