"""The four tools the model can ask for."""

from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from . import config
from .extract import clean, one_line, page_text
from .web import WebError, check_url

READER = "https://r.jina.ai/"  # optional outside service, off by default


@dataclass
class Lead:
    """Something a search found. It cannot be cited until its page is opened."""

    title: str
    url: str
    snippet: str = ""


@dataclass
class Result:
    ok: bool
    note: str  # one line for the live view
    leads: list[Lead] = field(default_factory=list)
    page: dict | None = None  # {url, title, text} when a page was read


def tidy_url(url: str) -> str:
    """One spelling per page, so the same page is not counted twice."""
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.lower().startswith("utm_")]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def site(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


class Tools:
    """web_search, search_wikipedia, search_reddit and read_full_page."""

    def __init__(self, web, engine, cache, reader_fallback=False):
        self.web = web
        self.engine = engine
        self.cache = cache
        self.reader_fallback = reader_fallback
        self.reddit_closed = False
        self.by_name = {
            "web_search": self.web_search,
            "search_wikipedia": self.search_wikipedia,
            "search_reddit": self.search_reddit,
            "read_full_page": self.read_full_page,
        }

    def run(self, name: str, value: str) -> Result:
        """Run one tool. Problems come back as a failed Result, never as a crash."""
        try:
            return self.by_name[name](value)
        except WebError as exc:
            return Result(False, str(exc))

    # ---------- searches ----------

    def web_search(self, query: str) -> Result:
        return self._search("web", query, self.engine)

    def search_wikipedia(self, query: str) -> Result:
        return self._search("wikipedia", query, self._ask_wikipedia)

    def search_reddit(self, query: str) -> Result:
        return self._search("reddit", query, self._ask_reddit)

    def _search(self, kind, query, ask) -> Result:
        found = self.cache.get(kind, query.lower())
        if found is None:
            found = ask(query)
            if found:
                self.cache.put(kind, query.lower(), found)
        leads = [
            Lead(one_line(f["title"], 100) or site(f["url"]), f["url"], one_line(f["snippet"], 300))
            for f in found
        ]
        if not leads:
            return Result(False, "nothing found")
        many = "result" if len(leads) == 1 else "results"
        return Result(True, f"{len(leads)} {many}, first: {leads[0].title}", leads)

    def _ask_wikipedia(self, query) -> list[dict]:
        reply = self.web.get_json(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query", "format": "json", "generator": "search",
                "gsrsearch": query, "gsrlimit": 3, "prop": "extracts|info",
                "exintro": 1, "explaintext": 1, "exlimit": 3, "inprop": "url",
            },
        )
        pages = (reply.get("query") or {}).get("pages") or {}
        return [
            {"title": f"{p['title']} (Wikipedia)", "url": p["fullurl"], "snippet": p.get("extract", "")}
            for p in sorted(pages.values(), key=lambda p: p.get("index", 0))
        ]

    def _ask_reddit(self, query) -> list[dict]:
        """Ask Reddit itself. It often refuses, so then use a web search of the site."""
        if not self.reddit_closed:
            try:
                reply = self.web.get_json(
                    "https://www.reddit.com/search.json",
                    params={"q": query, "sort": "relevance", "limit": 5},
                )
                posts = [p["data"] for p in reply["data"]["children"]]
                return [
                    {
                        "title": f"{p['title']} (r/{p['subreddit']})",
                        "url": f"https://www.reddit.com{p['permalink']}",
                        "snippet": p.get("selftext", ""),
                    }
                    for p in posts
                ]
            except (WebError, KeyError, TypeError):
                self.reddit_closed = True
        found = self.engine(f"site:reddit.com {query}")
        return [f for f in found if f".{site(f['url'])}".endswith(".reddit.com")]

    # ---------- reading ----------

    def read_full_page(self, url: str) -> Result:
        check_url(url)
        page = self.cache.get("page", tidy_url(url))
        if page is None:
            page = self._read(url)
            self.cache.put("page", tidy_url(url), page)
        return Result(True, f"{page['title']} ({len(page['text']):,} characters)", page=page)

    def _read(self, url) -> dict:
        problem = "no readable text on the page"
        try:
            fetched = self.web.get(url)
            title, text = page_text(fetched.body)
            if len(text) >= config.MIN_PAGE_CHARS:
                return {"url": fetched.url, "title": title or site(fetched.url), "text": text}
        except WebError as exc:
            problem = str(exc)
        if self.reader_fallback:
            fetched = self.web.get(READER + url)
            text = clean(fetched.body.decode("utf-8", "replace"))[: config.MAX_PAGE_CHARS].strip()
            if len(text) >= config.MIN_PAGE_CHARS:
                return {"url": url, "title": site(url), "text": text}
        raise WebError(problem)
