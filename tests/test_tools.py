"""Tools, search engines, cache and text extraction."""

import pytest
from conftest import BASIL, FakeWeb, fake_engine

from research_agent import config, search
from research_agent.cache import Cache
from research_agent.extract import clean, page_text
from research_agent.tools import READER, Tools
from research_agent.web import Fetched


def test_pages_are_read_on_this_computer():
    html = b"<html><head><title>Basil</title></head><body><nav>Menu Login</nav><article><p>"
    html += b"Basil likes warm windows and moist soil. " * 10
    html += b"</p></article><script>alert('hi')</script></body></html>"
    title, text = page_text(html)
    assert title == "Basil"
    assert "moist soil" in text and "alert" not in text


def test_hidden_characters_are_removed():
    assert clean("a\x1b[31mb\u200bc\U000e0041d\u202ee") == "a[31mbcde"


def test_reader_is_off_by_default():
    web = FakeWeb({})
    assert not Tools(web, fake_engine, Cache(None)).run("read_full_page", BASIL).ok
    assert web.visits == [BASIL]


def test_reader_is_used_only_when_allowed():
    web = FakeWeb({READER + BASIL: "Basil likes warm windows and moist soil. " * 10})
    result = Tools(web, fake_engine, Cache(None), reader_fallback=True).run("read_full_page", BASIL)
    assert result.ok and web.visits == [BASIL, READER + BASIL]


def test_nearly_empty_pages_fail():
    result = Tools(FakeWeb({BASIL: "Log in"}), fake_engine, Cache(None)).run("read_full_page", BASIL)
    assert not result.ok and "no readable text" in result.note


def test_reddit_falls_back_to_a_web_search_of_the_site():
    asked = []

    def engine(query, limit=7):
        asked.append(query)
        return [
            {"title": "Thread", "url": "https://www.reddit.com/r/plants/1", "snippet": ""},
            {"title": "Fake", "url": "https://notreddit.com/r/plants/2", "snippet": ""},
        ]

    web = FakeWeb()
    tools = Tools(web, engine, Cache(None))
    result = tools.run("search_reddit", "basil")
    assert asked == ["site:reddit.com basil"]
    assert [lead.url for lead in result.leads] == ["https://www.reddit.com/r/plants/1"]
    tools.run("search_reddit", "mint")
    assert len(web.visits) == 1  # a refusal is remembered


def test_wikipedia_results():
    class Wiki(FakeWeb):
        def get_json(self, url, params=None):
            page = {"index": 1, "title": "Basil", "fullurl": "https://en.wikipedia.org/wiki/Basil"}
            return {"query": {"pages": {"1": {**page, "extract": "Basil is a herb."}}}}

    result = Tools(Wiki(), fake_engine, Cache(None)).run("search_wikipedia", "basil")
    assert result.leads[0].title == "Basil (Wikipedia)"
    assert result.leads[0].snippet == "Basil is a herb."


def test_cache_saves_a_second_visit(tmp_path, monkeypatch):
    web = FakeWeb()
    for _ in range(2):
        assert Tools(web, fake_engine, Cache(tmp_path)).run("read_full_page", BASIL).ok
    assert len(web.visits) == 1
    monkeypatch.setattr(config, "CACHE_HOURS", 0)
    assert Cache(tmp_path).get("page", BASIL) is None


def test_cache_stays_small_and_survives_damage(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_FILES", 3)
    cache = Cache(tmp_path)
    for n in range(6):
        cache.put("page", str(n), "x")
    files = list(tmp_path.glob("*.json"))
    assert len(files) == 3
    for file in files:
        file.write_text("broken")
    assert all(cache.get("page", str(n)) is None for n in range(6))


@pytest.fixture
def engines(monkeypatch):
    """Pretend DuckDuckGo is down and Yahoo works on its second try."""
    asked = []

    class FakeDDGS:
        def __init__(self, timeout):
            pass

        def text(self, query, max_results, backend):
            asked.append(backend)
            if backend == "duckduckgo" or asked.count("yahoo") == 1:
                raise RuntimeError("No results found.")
            return [{"title": "A", "href": "https://a.example", "body": "b"}, {"title": "Ad", "href": "/go"}]

    monkeypatch.setattr(search, "DDGS", FakeDDGS)
    return asked


def test_a_failing_engine_is_rested(engines):
    engine = search.SearchEngine(sleep=lambda s: None)
    assert [r["url"] for r in engine("basil")] == ["https://a.example"]
    engine("mint")
    assert engines == ["duckduckgo", "yahoo", "yahoo", "yahoo"]


@pytest.mark.parametrize("url, good", [
    ("https://plants.example/basil?page=2", True),
    ("https://shop.example/s?hvadid=123&tag=x", False),
    ("https://www.bing.com/aclick?ld=1", False),
    ("/go/v1/abc", False),
])
def test_adverts_are_left_out(url, good):
    assert search.usable(url) is good


def test_a_redirected_page_is_recorded_where_it_ended():
    class Moved(FakeWeb):
        def get(self, url, params=None, kinds=()):
            return Fetched("https://plants.example/new", super().get(BASIL).body, "text/html")

    result = Tools(Moved(), fake_engine, Cache(None)).run("read_full_page", BASIL)
    assert result.page["url"] == "https://plants.example/new"
