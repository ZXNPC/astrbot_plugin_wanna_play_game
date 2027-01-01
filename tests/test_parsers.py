import asyncio
import pathlib
import re

from app import gamer520, online_fix

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"


def read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_onlinefix_search_parser():
    hits = online_fix.parse_search_html(read("onlinefix_search.html"))
    assert len(hits) == 1
    assert "CyberCorp" in hits[0]["title"]
    assert "/games/adventures/17754-cybercorp-po-seti.html" in hits[0]["page_url"]


def test_onlinefix_detail_parser():
    hit = {
        "title": "CyberCorp по сети",
        "page_url": "https://online-fix.me/games/adventures/17754-cybercorp-po-seti.html",
    }
    cand = online_fix.parse_detail_html(read("onlinefix_detail.html"), hit)
    assert cand.kind == "full"
    assert cand.password == "online-fix.me"
    # fixture 只含需 Referer 的站内下载入口，详情页外直接打开会 401
    assert cand.links == []


def test_onlinefix_guarded_url_classification():
    assert online_fix.is_onlinefix_guarded_url(
        "https://uploads.online-fix.me:2053/uploads/Game/"
    )
    assert online_fix.is_onlinefix_guarded_url("https://drive.online-fix.me:2053/Game")
    assert online_fix.is_onlinefix_guarded_url(
        "https://hosters.online-fix.me:2053/Game"
    )
    assert not online_fix.is_onlinefix_guarded_url(
        "https://online-fix.me/games/1-game.html"
    )
    assert not online_fix.is_onlinefix_guarded_url("https://mega.nz/file/abc")


def test_onlinefix_detail_parser_keeps_external_netdisk():
    hit = {
        "title": "Game по сети",
        "page_url": "https://online-fix.me/games/1-game.html",
    }
    html = """
<a href="https://uploads.online-fix.me:2053/uploads/Game/">server</a>
<a href="https://mega.nz/file/abc">mega</a>
"""
    cand = online_fix.parse_detail_html(html, hit)
    assert [link.url for link in cand.links] == ["https://mega.nz/file/abc"]


def test_gamer520_search_parser():
    hits = gamer520.parse_search_html(read("gamer520_search.html"))
    assert len(hits) >= 10
    for hit in hits:
        assert re.fullmatch(r"https?://(?:www\.)?(?:gamer520|gamers520)\.com/\d+\.html", hit["page_url"])
        assert hit["title"]


def test_gamer520_search_parser_skips_non_game_categories():
    html = """
<article class="post">
  <span class="meta-category"><a href="https://www.gamer520.com/xgq">修改器</a></span>
  <h2 class="entry-title"><a href="https://www.gamer520.com/108170.html">幸福工厂|修改器</a></h2>
</article>
<article class="post">
  <span class="meta-category"><a href="https://www.gamer520.com/pcplay">PC PLAY</a></span>
  <h2 class="entry-title"><a href="https://www.gamer520.com/45746.html">幸福工厂 正式版</a></h2>
</article>
"""
    hits = gamer520.parse_search_html(html)
    assert [hit["page_url"] for hit in hits] == ["https://www.gamer520.com/45746.html"]


def test_gamer520_article_parser():
    hit = {
        "title": "超英派遣中心 Dispatch",
        "page_url": "https://www.gamer520.com/105821.html",
    }
    cand = gamer520.parse_article_html(read("gamer520_article.html"), hit)
    urls = [link.url for link in cand.links]
    assert any("pan.xunlei.com" in u for u in urls)
    assert any("pan.baidu.com" in u for u in urls)
    assert any("pan.quark.cn" in u for u in urls)
    assert cand.password == "laoquzhang.com"
    assert any(link.extra for link in cand.links)


def test_gamer520_download_gate_and_redirect_helpers():
    html = '<div class="widget-pay"><a class="go-down" data-id="45746">获取资源</a></div>'
    assert gamer520.extract_download_gate(html) == "45746"
    assert gamer520.extract_download_gate("<article></article>") is None
    go_page = "<script>window.location='https://pan.quark.cn/s/abc';</script>"
    assert (
        gamer520.extract_redirect_target(go_page)
        == "https://pan.quark.cn/s/abc"
    )


def test_gamer520_extract_gate_href_new_markup():
    # 新版主题：class 变为 go-downblank，门禁地址直接写在 href 里，无 data-id。
    html = (
        '<div class="widget widget-pay"><div class="pay-box">'
        '<a target="_blank" href="https://www.gamer520.com/go?post_id=4121" '
        'class="go-downblank btn btn--secondary btn--block">立即下载</a>'
        "</div></div>"
    )
    assert gamer520.extract_gate_href(html) == "/go?post_id=4121"
    rel = '<div class="widget-pay"><a href="/go?post_id=99">x</a></div>'
    assert gamer520.extract_gate_href(rel) == "/go?post_id=99"
    assert gamer520.extract_gate_href("<article></article>") == ""


def test_gamer520_article_without_netdisk_links_keeps_links_empty():
    html = '<article><div class="entry-content"><p>只有介绍，没有网盘。</p></div></article>'
    hit = {"title": "x", "page_url": "https://www.gamer520.com/1.html"}
    cand = gamer520.parse_article_html(html, hit)
    # 文章页入口由 page_url 承担，links 不应再出现“文章页”伪链接。
    assert cand.links == []


class _FakeResponse:
    def __init__(self, text: str):
        self.text = text

    def raise_for_status(self):
        return None


def test_gamer520_resolve_article_follows_hidden_gate(monkeypatch):
    page_url = "https://www.gamer520.com/45746.html"
    article_html = """
<article>
  <div class="entry-content"><p><strong>解压密码:laoquzhang.com</strong></p></div>
</article>
<div class="widget-pay"><a class="go-down" data-id="45746">获取资源</a></div>
"""
    go_html = "<script>window.location='https://pan.quark.cn/s/abc';</script>"

    class _FakeClient:
        async def post(self, url, data=None, headers=None):
            assert data == {"action": "user_down_ajax", "post_id": "45746"}
            return _FakeResponse('{"status":"1","msg":"/go?post_id=45746"}')

    async def fake_fetch(client, url, **kwargs):
        if url == page_url:
            return _FakeResponse(article_html)
        return _FakeResponse(go_html)

    monkeypatch.setattr(gamer520, "fetch", fake_fetch)
    monkeypatch.setattr(gamer520.random, "uniform", lambda *_: 0)
    cand = asyncio.run(
        gamer520.resolve_article(
            _FakeClient(),
            {"title": "幸福工厂 正式版", "page_url": page_url},
        )
    )
    assert cand.links[0].url == "https://pan.quark.cn/s/abc"
    assert cand.password == "laoquzhang.com"


def test_gamer520_resolve_article_follows_direct_gate_href(monkeypatch):
    """新版主题：门禁是页面里直接的 /go?post_id= 链接，无需 admin-ajax。"""
    page_url = "https://www.gamer520.com/4121.html"
    article_html = (
        '<article><div class="entry-content"><p>赛博朋克2077</p></div></article>'
        '<div class="widget-pay"><a class="go-downblank" '
        'href="https://www.gamer520.com/go?post_id=4121">立即下载</a></div>'
    )
    go_html = "<script>window.location='https://520.gamers520.com/41553.html';</script>"
    nested_html = (
        '<div class="entry-content">'
        '<a href="https://pan.quark.cn/s/abc">夸克网盘</a>'
        "</div>"
    )

    class _FakeClient:
        async def post(self, url, data=None, headers=None):
            raise AssertionError("新版直链门禁不应触发 admin-ajax")

    async def fake_fetch(client, url, **kwargs):
        if url == page_url:
            return _FakeResponse(article_html)
        if url == "https://www.gamer520.com/go?post_id=4121":
            return _FakeResponse(go_html)
        if url == "https://520.gamers520.com/41553.html":
            return _FakeResponse(nested_html)
        raise AssertionError(f"unexpected fetch: {url}")

    monkeypatch.setattr(gamer520, "fetch", fake_fetch)
    monkeypatch.setattr(gamer520.random, "uniform", lambda *_: 0)
    cand = asyncio.run(
        gamer520.resolve_article(
            _FakeClient(),
            {"title": "赛博朋克2077", "page_url": page_url},
        )
    )
    assert [link.url for link in cand.links] == ["https://pan.quark.cn/s/abc"]
