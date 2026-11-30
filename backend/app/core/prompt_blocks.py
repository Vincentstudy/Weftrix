"""系统提示词扩展片段合并。

插件指令、技能指令等「附加能力说明」共用同一套排版规则：
每块由标签（如「【技能：xxx】」）+ 正文组成，正文为空则跳过。
"""
from __future__ import annotations


def merge_prompt_blocks(blocks: list[tuple[str, str]]) -> str:
    """把 (标签, 正文) 指令块合并为一段可直接拼到系统提示词末尾的文本。

    无有效块时返回空串；否则以空行开头，调用方可直接 ``prompt + fragment``。
    """
    parts: list[str] = []
    for label, text in blocks:
        body = (text or "").strip()
        if not body:
            continue
        parts.append(f"{label}\n{body}" if label else body)
    if not parts:
        return ""
    return "\n\n" + "\n\n".join(parts)
