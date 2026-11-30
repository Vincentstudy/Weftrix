"""技能包（zip）解析与落盘。

支持两种清单格式（优先 skill.yaml，其次 SKILL.md）：
- skill.yaml / skill.yml：name、description、instruction（兼容 prompt/body/content）
- SKILL.md：可选 YAML frontmatter（name/description）+ 正文作为技能指令

包内其余文件按相对路径原样保存，供后续扩展（脚本、模板等）。
"""
from __future__ import annotations

import io
import re
import shutil
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import yaml

from ..config import settings

# 上传包体积上限（压缩后）
MAX_PACKAGE_BYTES = 20 * 1024 * 1024
# 解压后单文件 / 总大小上限，防止压缩炸弹
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TOTAL_BYTES = 30 * 1024 * 1024
MAX_ENTRIES = 300
# 技能指令最大长度（注入系统提示词，过大会挤占上下文）
MAX_INSTRUCTION_CHARS = 32000

_IGNORED_NAMES = {"__MACOSX", ".DS_Store", "Thumbs.db", "desktop.ini"}
_INSTRUCTION_KEYS = ("instruction", "instructions", "prompt", "body", "content")


class SkillPackageError(ValueError):
    """技能包非法（格式、体积、结构等问题），接口层转换为 400。"""


@dataclass
class ParsedSkillPackage:
    name: str
    description: str
    instruction: str
    files: list[str] = field(default_factory=list)
    entries: list[tuple[str, bytes]] = field(default_factory=list)


def _safe_parts(raw: str) -> tuple[str, ...] | None:
    """规范化 zip 内路径并拦截目录穿越；非法路径返回 None。"""
    path = PurePosixPath(raw.replace("\\", "/").strip())
    if path.is_absolute():
        return None
    parts = tuple(part for part in path.parts if part not in ("", "."))
    if not parts or any(part == ".." for part in parts):
        return None
    return parts


def _read_entries(data: bytes) -> list[tuple[str, bytes]]:
    """读取 zip 条目（过滤目录/系统垃圾文件），并做过体积校验。"""
    if len(data) > MAX_PACKAGE_BYTES:
        raise SkillPackageError(f"技能包不能超过 {MAX_PACKAGE_BYTES // (1024 * 1024)}MB")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise SkillPackageError("不是有效的 zip 文件") from exc

    entries: list[tuple[str, bytes]] = []
    total = 0
    with archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            parts = _safe_parts(info.filename)
            if parts is None:
                raise SkillPackageError(f"技能包含非法路径: {info.filename}")
            if any(part in _IGNORED_NAMES for part in parts):
                continue
            if info.file_size > MAX_FILE_BYTES:
                raise SkillPackageError(f"技能包内单文件过大: {info.filename}")
            content = archive.read(info)
            total += len(content)
            if total > MAX_TOTAL_BYTES:
                raise SkillPackageError("技能包解压后体积超过限制")
            entries.append(("/".join(parts), content))
            if len(entries) > MAX_ENTRIES:
                raise SkillPackageError(f"技能包内文件数量不能超过 {MAX_ENTRIES}")
    if not entries:
        raise SkillPackageError("技能包为空")
    return entries


def _strip_single_root(entries: list[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    """若所有文件都在同一个顶层目录下（常见压缩方式），去掉该层目录。"""
    roots = {path.split("/", 1)[0] for path, _ in entries}
    if len(roots) != 1:
        return entries
    root = next(iter(roots))
    if all("/" in path for path, _ in entries):
        return [(path.split("/", 1)[1], content) for path, content in entries]
    return entries


def _decode(content: bytes) -> str:
    return content.decode("utf-8-sig", errors="replace")


def _first_line(text: str) -> str:
    """取正文首个有效行作为描述兜底（去掉 Markdown 标题符号）。"""
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith(("---", "```", "|")):
            return re.sub(r"^#{1,6}\s*", "", line)[:240]
    return ""


def _parse_yaml(text: str) -> tuple[str, str, str]:
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise SkillPackageError(f"skill.yaml 解析失败: {exc}") from exc
    if not isinstance(data, dict):
        raise SkillPackageError("skill.yaml 必须是键值结构")
    instruction = ""
    for key in _INSTRUCTION_KEYS:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            instruction = value.strip()
            break
    return (
        str(data.get("name") or "").strip(),
        str(data.get("description") or "").strip(),
        instruction,
    )


_FRONTMATTER = re.compile(r"^\s*---\s*\n(.*?)\n---\s*\n?(.*)$", re.S)


def _parse_markdown(text: str) -> tuple[str, str, str]:
    body = text
    name = description = ""
    match = _FRONTMATTER.match(text)
    if match:
        try:
            meta = yaml.safe_load(match.group(1)) or {}
        except yaml.YAMLError as exc:
            raise SkillPackageError(f"SKILL.md frontmatter 解析失败: {exc}") from exc
        if isinstance(meta, dict):
            name = str(meta.get("name") or "").strip()
            description = str(meta.get("description") or "").strip()
        body = match.group(2)
    return name, description, body.strip()


def _manifest_entry(entries: list[tuple[str, bytes]]) -> tuple[str, bytes] | None:
    """按优先级挑选清单文件：skill.yaml > SKILL.md > README.md > 根级 md/txt。"""
    by_lower = {path.lower(): (path, content) for path, content in entries}
    for candidate in ("skill.yaml", "skill.yml", "skill.md", "readme.md"):
        hit = by_lower.get(candidate)
        if hit:
            return hit
    for path, content in entries:
        if "/" not in path and path.lower().endswith(".md"):
            return path, content
    return None


def parse_skill_package(data: bytes, filename: str) -> ParsedSkillPackage:
    """解析技能包内容，返回可落库的元信息与文件条目。"""
    entries = _strip_single_root(_read_entries(data))
    manifest = _manifest_entry(entries)
    if manifest is None:
        raise SkillPackageError(
            "技能包中未找到技能清单：请包含 SKILL.md 或 skill.yaml（也可用 README.md）"
        )

    manifest_path, content = manifest
    text = _decode(content)
    if manifest_path.lower().endswith((".yaml", ".yml")):
        name, description, instruction = _parse_yaml(text)
        # yaml 只给元信息时，退回同包内的 Markdown 正文
        if not instruction:
            for path, raw in entries:
                if path != manifest_path and path.lower().endswith(".md"):
                    _, _, instruction = _parse_markdown(_decode(raw))
                    if instruction:
                        break
    elif manifest_path.lower().endswith(".md"):
        name, description, instruction = _parse_markdown(text)
    else:
        raise SkillPackageError("技能包中的技能清单格式不受支持")

    if not instruction:
        raise SkillPackageError("技能包中的技能指令为空，请补充正文内容")
    if len(instruction) > MAX_INSTRUCTION_CHARS:
        raise SkillPackageError(
            f"技能指令过长（超过 {MAX_INSTRUCTION_CHARS} 字符），请拆分或精简"
        )

    fallback_name = Path(filename).stem or "未命名技能"
    name = (name or fallback_name)[:64]
    description = (description or _first_line(instruction))[:256]
    return ParsedSkillPackage(
        name=name,
        description=description,
        instruction=instruction,
        files=[path for path, _ in entries],
        entries=entries,
    )


def write_skill_package(skill_id: str, data: bytes, entries: list[tuple[str, bytes]]) -> None:
    """把原始 zip 与解压后的文件写入技能包目录。

    先清理同名目录再直接写入：技能 id 全局唯一，无需原子替换，
    同时避免 Windows 上「临时目录 rename 目标」偶发被占用的问题。
    """
    target = settings.skill_packages_dir / skill_id
    shutil.rmtree(target, ignore_errors=True)
    try:
        target.mkdir(parents=True, exist_ok=True)
        (target / "package.zip").write_bytes(data)
        for rel_path, content in entries:
            dest = target / "files" / rel_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
    except OSError:
        shutil.rmtree(target, ignore_errors=True)
        raise


def remove_skill_package(skill_id: str) -> None:
    """删除技能时清理其技能包目录。"""
    shutil.rmtree(settings.skill_packages_dir / skill_id, ignore_errors=True)


def package_path(skill_id: str) -> Path:
    return settings.skill_packages_dir / skill_id / "package.zip"
