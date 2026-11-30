"""联网搜索能力：检索与配置状态查询（编排逻辑仍在 core.web_search）。"""
from __future__ import annotations

from typing import Any

from ..registry import capability
from ._platform_shared import EMPTY_PARAMS, PLUGIN_WEB, SessionLocal, _params, _set_int


@capability(
    "web_search",
    kind="platform",
    title="联网搜索",
    plugin_key=PLUGIN_WEB,
    metadata={
        "description": (
            "使用设置中配置的搜索引擎执行联网检索，返回标题、URL、摘要与来源引擎；"
            "适合查询实时信息，回答时用 Markdown 链接标注来源 URL"
        ),
        "parameters": _params(
            {
                "query": {"type": "string", "description": "检索关键词或完整问题"},
                "max_results": {"type": "integer", "description": "返回条数，1-10，默认 5"},
            },
            ["query"],
        ),
    },
)
def web_search(args: dict[str, Any]) -> dict[str, Any]:
    """使用设置中保存的搜索引擎执行一次联网检索（只读）。"""
    from ...web_search import WebSearchError, config_brief, search_with_saved_config

    query = str(args.get("query") or "").strip()
    if not query:
        raise ValueError("web_search 需要 query 参数")
    limit = _set_int(args, "max_results", 5, 1, 10)
    with SessionLocal() as db:
        try:
            results = search_with_saved_config(db, query, max_results=limit)
        except WebSearchError as exc:
            return {"ok": False, "error": str(exc), "query": query, "results": []}
        from ....models import WebSearchConfig

        cfg = db.get(WebSearchConfig, "default")
        brief = config_brief(cfg) if cfg is not None else {}
    return {
        "ok": True,
        "query": query,
        "provider": brief.get("provider", ""),
        "provider_label": brief.get("provider_label", ""),
        "total": len(results),
        "results": results,
    }


@capability(
    "web_search_status",
    kind="platform",
    title="联网搜索状态",
    plugin_key=PLUGIN_WEB,
    metadata={
        "description": "查看联网搜索是否开启、当前搜索引擎与最大结果数（不含密钥）",
        "parameters": EMPTY_PARAMS,
    },
)
def web_search_status(_args: dict[str, Any]) -> dict[str, Any]:
    """联网搜索配置摘要（不回显密钥），便于确认当前引擎是否可用。"""
    from ...web_search import config_brief

    with SessionLocal() as db:
        from ....models import WebSearchConfig

        cfg = db.get(WebSearchConfig, "default")
        brief = config_brief(cfg) if cfg is not None else {}
    return brief or {"enabled": False, "configured": False}
