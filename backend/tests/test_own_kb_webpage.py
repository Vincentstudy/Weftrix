"""自有知识库网页导入测试：正文提取、抓取校验、入库切片与检索召回。"""
from __future__ import annotations

import httpx
import pytest

from app.core.own_kb import (
    UnsupportedDocument,
    extract_webpage_title,
    fetch_webpage,
    parse_webpage,
    webpage_to_text,
)

PAGE_HTML = """<!DOCTYPE html>
<html>
<head>
  <title>支付网关部署指南</title>
  <script>window.cfg = {secret: 'token-123'}</script>
  <style>.a { color: red; }</style>
</head>
<body>
  <nav><a href="/">首页</a><a href="/docs">文档</a></nav>
  <article>
    <h1>部署步骤</h1>
    <p>第一步：申请证书，证书包含网关域名与有效期。</p>
    <div>第二步：配置网关连接池，最大连接数建议 200。</div>
    <ul><li>证书路径 /etc/cert/gateway.pem</li></ul>
  </article>
  <footer>版权所有 &copy; 2026</footer>
</body>
</html>"""


def _create_kb(client: httpx.Client, name: str) -> dict:
    resp = client.post("/api/kb", json={"name": name, "description": "测试知识库", "enabled": True})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_webpage_text_extraction():
    title, text = parse_webpage(PAGE_HTML)
    assert title == "支付网关部署指南"
    assert "部署步骤" in text
    assert "最大连接数建议 200" in text
    assert "/etc/cert/gateway.pem" in text
    # 脚本、样式与实体均被正确处理
    assert "secret" not in text
    assert "color: red" not in text
    assert "©" in text


def test_webpage_extraction_edge_cases():
    assert extract_webpage_title("<html><body>无标题</body></html>") == ""
    assert webpage_to_text("") == ""
    with pytest.raises(UnsupportedDocument):
        parse_webpage("<html><body>   </body></html>")


async def test_fetch_webpage_via_mock_transport():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ok":
            return httpx.Response(200, html=PAGE_HTML)
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    url, raw_html, size = await fetch_webpage("http://testserver/ok", transport=transport)
    assert url == "http://testserver/ok"
    assert "部署步骤" in raw_html
    assert size > 0

    with pytest.raises(UnsupportedDocument):
        await fetch_webpage("http://testserver/missing", transport=transport)
    with pytest.raises(UnsupportedDocument):
        await fetch_webpage("ftp://testserver/file")


def test_import_webpage_endpoint(client, monkeypatch):
    kb = _create_kb(client, "网页导入库")

    async def fake_fetch(url: str, *, transport=None):
        return url, PAGE_HTML, len(PAGE_HTML.encode("utf-8"))

    monkeypatch.setattr("app.api.kb.fetch_webpage", fake_fetch)

    resp = client.post(
        f"/api/kb/{kb['id']}/webpages", json={"url": "https://docs.example.com/deploy"}
    )
    assert resp.status_code == 200, resp.text
    doc = resp.json()
    assert doc["title"] == "支付网关部署指南"
    assert doc["filename"] == "https://docs.example.com/deploy"
    assert doc["content_type"] == "text/html"
    assert doc["chunk_count"] >= 1
    assert doc["status"] == "ready"
    assert doc["char_count"] > 50

    chunks = client.get(f"/api/kb/documents/{doc['id']}/chunks").json()
    assert chunks["total"] >= 1
    joined = "\n".join(item["content"] for item in chunks["chunks"])
    assert "连接池" in joined

    # 导入的网页正文可被检索召回
    hit = client.post(
        "/api/kb/search",
        json={"question": "网关连接池最大连接数是多少", "kb_ids": [kb["id"]]},
    ).json()
    assert hit["hits"]
    assert hit["hits"][0]["doc_title"] == "支付网关部署指南"

    # 自定义标题覆盖页面标题
    resp2 = client.post(
        f"/api/kb/{kb['id']}/webpages",
        json={"url": "https://docs.example.com/ops", "title": "运维手册"},
    )
    assert resp2.status_code == 200
    assert resp2.json()["title"] == "运维手册"

    # 页面没有正文时给出明确提示
    async def fake_empty(url: str, *, transport=None):
        return url, "<html><body>   </body></html>", 40

    monkeypatch.setattr("app.api.kb.fetch_webpage", fake_empty)
    resp3 = client.post(
        f"/api/kb/{kb['id']}/webpages", json={"url": "https://docs.example.com/blank"}
    )
    assert resp3.status_code == 400
    assert "正文" in resp3.json()["detail"]


def test_import_webpage_rejects_qa_kb_and_bad_url(client):
    qa_kb = _create_kb(client, "问答库网页拒绝")
    resp = client.put(
        f"/api/kb/{qa_kb['id']}",
        json={"name": "问答库网页拒绝", "description": "", "enabled": True, "kb_type": "qa"},
    )
    assert resp.status_code == 200
    resp = client.post(f"/api/kb/{qa_kb['id']}/webpages", json={"url": "https://example.com"})
    assert resp.status_code == 400
    assert "问答类型" in resp.json()["detail"]

    doc_kb = _create_kb(client, "非法地址库")
    resp = client.post(f"/api/kb/{doc_kb['id']}/webpages", json={"url": "ftp://example.com/file"})
    assert resp.status_code == 400
    assert "http" in resp.json()["detail"]
