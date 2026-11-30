"""技能运行时：按 Preset 绑定关系解析技能并生成系统提示词扩展。

技能只承载行为指令（不声明工具），因此注入后对 Chat / Agent 两种模式
以及本地 / SDK 两种运行时都同样生效。
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .prompt_blocks import merge_prompt_blocks

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from ..models import Skill


def bound_skills(db: "Session", preset: Any) -> list["Skill"]:
    """解析某 Preset 绑定的技能：仅返回「已绑定 + 已启用」的项，保持绑定顺序。

    skill_ids 为 None 或 [] 时返回空列表——未绑定技能的预设完全不受影响。
    """
    from ..models import Skill

    ids = getattr(preset, "skill_ids", None) if preset is not None else None
    if not ids:
        return []
    rows = db.query(Skill).filter(Skill.id.in_(ids), Skill.enabled.is_(True)).all()
    by_id = {row.id: row for row in rows}
    return [by_id[skill_id] for skill_id in ids if skill_id in by_id]


def build_skill_fragment(skills: list["Skill"]) -> str:
    """把技能合并为系统提示词扩展片段。"""
    return merge_prompt_blocks(
        [(f"【技能：{skill.name}】", skill.instruction) for skill in skills]
    )
