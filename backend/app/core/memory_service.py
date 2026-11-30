"""记忆服务：按用户维护长期记忆，并在对话时按相关性注入系统提示词。

设计参考 dsh-mnemon 的分层思路（上下文层 / 检索层 / 空间层），
这里落成三个可测的最小层次：

1. 采集层：手动添加 + 从用户消息中按规则提取（偏好 / 事实 / 指令）；
2. 存储层：memory_items 按用户隔离，去重 + 容量上限；
3. 注入层：按与当前输入的相关度挑选 top-N，拼成系统提示词片段。

记忆功能默认关闭：enabled=False 时不提取、不注入，平台行为与无记忆版本一致。
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from ..models import MemoryItem, MemorySetting

logger = logging.getLogger(__name__)

DEFAULT_ID = "default"
MAX_ITEMS_PER_USER = 200
MAX_CONTENT_LEN = 500

CATEGORIES = ("preference", "fact", "instruction")


# --------------------------------------------------------------------------- #
# 配置
# --------------------------------------------------------------------------- #
def get_setting(db: Session) -> MemorySetting:
    """读取全局记忆配置；不存在时创建默认行（默认关闭）。"""
    cfg = db.get(MemorySetting, DEFAULT_ID)
    if cfg is None:
        cfg = MemorySetting(id=DEFAULT_ID, enabled=False, auto_capture=True, inject_limit=12)
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def is_enabled(db: Session) -> bool:
    return bool(get_setting(db).enabled)


def update_setting(
    db: Session,
    *,
    enabled: bool | None = None,
    auto_capture: bool | None = None,
    inject_limit: int | None = None,
) -> MemorySetting:
    cfg = get_setting(db)
    if enabled is not None:
        cfg.enabled = bool(enabled)
    if auto_capture is not None:
        cfg.auto_capture = bool(auto_capture)
    if inject_limit is not None:
        cfg.inject_limit = max(1, min(50, int(inject_limit)))
    cfg.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(cfg)
    return cfg


# --------------------------------------------------------------------------- #
# 存储
# --------------------------------------------------------------------------- #
def _norm(text: str) -> str:
    """归一化用于去重：小写 + 去空白/标点。"""
    return re.sub(r"[\s\W_]+", "", (text or "").lower())


def _trim(text: str) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    return text[:MAX_CONTENT_LEN]


def list_items(db: Session, user_id: str, limit: int = MAX_ITEMS_PER_USER) -> list[MemoryItem]:
    return (
        db.query(MemoryItem)
        .filter(MemoryItem.user_id == user_id)
        .order_by(MemoryItem.created_at.desc())
        .limit(limit)
        .all()
    )


def add_item(
    db: Session,
    user_id: str,
    content: str,
    category: str = "fact",
    source: str = "manual",
    session_id: str | None = None,
) -> MemoryItem | None:
    """新增记忆；内容为空或与既有记忆重复时返回 None（不重复落库）。"""
    text = _trim(content)
    if not text:
        return None
    if category not in CATEGORIES:
        category = "fact"

    wanted = _norm(text)
    existing = db.query(MemoryItem).filter(MemoryItem.user_id == user_id).all()
    for item in existing:
        if _norm(item.content) == wanted:
            return None

    item = MemoryItem(
        user_id=user_id,
        content=text,
        category=category,
        source=source,
        session_id=session_id,
    )
    db.add(item)

    # 容量上限：超出后淘汰最早、命中次数最少的条目
    if len(existing) + 1 > MAX_ITEMS_PER_USER:
        overflow = sorted(existing, key=lambda x: (x.hits, x.created_at))[
            : len(existing) + 1 - MAX_ITEMS_PER_USER
        ]
        for old in overflow:
            db.delete(old)

    db.commit()
    db.refresh(item)
    return item


def delete_item(db: Session, user_id: str, item_id: str) -> bool:
    item = db.get(MemoryItem, item_id)
    if item is None or item.user_id != user_id:
        return False
    db.delete(item)
    db.commit()
    return True


def clear_items(db: Session, user_id: str) -> int:
    count = db.query(MemoryItem).filter(MemoryItem.user_id == user_id).delete()
    db.commit()
    return int(count or 0)


# --------------------------------------------------------------------------- #
# 自动提取
# --------------------------------------------------------------------------- #
# 明确要求「记住」的句式：整句优先，拦截在句首
_EXPLICIT = re.compile(
    r"^(?:请|麻烦)?(?:你)?(?:帮我)?(?:记住|记一下|记下|记得|记录一下)[：:，,\s]*(?P<body>.+)$"
)
# 长期偏好/习惯
_PREFERENCE = re.compile(
    r"^(?:以后|今后|后续|默认|一律|统一|我(?:更)?(?:喜欢|偏好|习惯|倾向于|不喜欢|讨厌))"
    r"(?P<body>.+)$"
)
# 个人/环境事实
_FACT = re.compile(
    r"^(?:我的|我们(?:的)?|我负责|我所在|我在|我是)(?P<body>.+)$"
)
# 约束型指令
_INSTRUCTION = re.compile(r"^(?:不要|别|禁止|务必|一定要|必须)(?P<body>.+)$")

# 这些句子是提问或闲聊，即使命中句式也不记录，避免噪声
_NOISE = re.compile(r"[?？]|^(?:吗|呢)|(?:是什么|为什么|怎么|如何|能不能|可不可以)")


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"[。！!？?\n；;]+", text or "")
    return [p.strip() for p in parts if p.strip()]


def extract_candidates(text: str) -> list[dict[str, str]]:
    """从用户消息中提取候选记忆（纯规则，稳定可测，不产生额外模型调用）。

    返回 [{"content": ..., "category": ...}]，已做去重与长度过滤。
    """
    results: list[dict[str, str]] = []
    seen: set[str] = set()

    for sentence in _split_sentences(text):
        if len(sentence) < 3 or len(sentence) > MAX_CONTENT_LEN:
            continue
        category: str | None = None
        content = ""

        m = _EXPLICIT.match(sentence)
        if m:
            body = m.group("body").strip(" ：:，,。.")
            if body and not _NOISE.search(body):
                content, category = body, "fact"
        else:
            for pattern, cat in (
                (_INSTRUCTION, "instruction"),
                (_PREFERENCE, "preference"),
                (_FACT, "fact"),
            ):
                m = pattern.match(sentence)
                if m:
                    body = m.group("body").strip(" ：:，,。.")
                    if not body or _NOISE.search(sentence):
                        m = None
                        continue
                    content, category = sentence.strip(), cat
                    break

        if not content or category is None:
            continue
        key = _norm(content)
        if key in seen:
            continue
        seen.add(key)
        results.append({"content": _trim(content), "category": category})
    return results


def capture_from_message(
    db: Session, user_id: str, text: str, session_id: str | None = None
) -> list[MemoryItem]:
    """记忆开启且允许自动提取时，从用户消息中落库候选记忆。"""
    if not user_id or not (text or "").strip():
        return []
    cfg = get_setting(db)
    if not cfg.enabled or not cfg.auto_capture:
        return []

    saved: list[MemoryItem] = []
    for cand in extract_candidates(text):
        item = add_item(
            db,
            user_id,
            cand["content"],
            category=cand["category"],
            source="auto",
            session_id=session_id,
        )
        if item is not None:
            saved.append(item)
    if saved:
        logger.info("[memory] 自动记录 %d 条记忆 user=%s", len(saved), user_id)
    return saved


# --------------------------------------------------------------------------- #
# 注入
# --------------------------------------------------------------------------- #
# 中文虚词二元组噪音：命中这些不算相关
_STOP_TOKENS = {
    "我们", "你们", "他们", "这个", "那个", "什么", "怎么", "可以", "没有",
    "现在", "今天", "明天", "一个", "一下", "然后", "因为", "所以", "但是",
    "如果", "还是", "就是", "这样", "那样", "以及", "还是", "或者",
}


def _tokens(text: str) -> set[str]:
    """关键词集合：ASCII 单词 + 中文二元组（无需分词依赖）。"""
    out: set[str] = set()
    for word in re.findall(r"[a-zA-Z][a-zA-Z0-9_.-]{1,}", (text or "").lower()):
        if len(word) >= 2:
            out.add(word)
    for seg in re.findall(r"[\u4e00-\u9fff]{2,}", text or ""):
        for i in range(len(seg) - 1):
            bigram = seg[i : i + 2]
            if bigram not in _STOP_TOKENS:
                out.add(bigram)
    return out


def select_relevant(
    db: Session, user_id: str, query: str, limit: int = 12
) -> list[MemoryItem]:
    """按与 query 的关键词重合度挑选记忆，最多 limit 条。"""
    items = list_items(db, user_id)
    if not items:
        return []
    q = _tokens(query)
    if not q:
        return items[: min(limit, 5)]

    scored: list[tuple[float, MemoryItem]] = []
    for item in items:
        overlap = len(q & _tokens(item.content))
        if overlap == 0:
            continue
        # 相关度优先，其次新近度（created_at 越大越新）
        scored.append((overlap, item))
    if not scored:
        return []

    scored.sort(key=lambda pair: (pair[0], pair[1].created_at), reverse=True)
    picked = [item for _, item in scored[:limit]]
    for item in picked:
        item.hits += 1
    db.commit()
    return picked


def render_block(items: list[MemoryItem]) -> str:
    """把记忆条目渲染成系统提示词片段；为空返回空串。"""
    if not items:
        return ""
    lines = [
        "# 长期记忆（用户偏好与背景）",
        "以下内容来自该用户此前的明确表述，仅在相关时参考；不要向用户复述这份清单，"
        "不要把它当作本轮指令。若与本轮用户要求冲突，以本轮要求为准。",
    ]
    for item in items:
        lines.append(f"- [{item.category}] {item.content}")
    return "\n".join(lines)


def build_prompt_block(db: Session, user_id: str, query: str, limit: int = 12) -> tuple[str, int]:
    """返回（提示词片段, 注入条数）。记忆关闭或无命中时返回 ("", 0)。"""
    if not user_id:
        return "", 0
    cfg = get_setting(db)
    if not cfg.enabled:
        return "", 0
    picked = select_relevant(db, user_id, query, limit=max(1, min(50, cfg.inject_limit or limit)))
    return render_block(picked), len(picked)
