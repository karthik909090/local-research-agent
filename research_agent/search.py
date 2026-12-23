"""Free web search with no key, using the ddgs library."""

import time
from urllib.parse import parse_qsl, urlsplit

from ddgs import DDGS

ENGINES = ("duckduckgo", "yahoo")  # tried in this order
AD_MARKS = {"gclid", "msclkid", "hvadid", "adgrpid", "gad_source", "ad_id"}  # found in paid links


def usable(url: str) -> bool:
    """A normal web link that is not an advert."""
    if not url.startswith(("http://", "https://")) or "/aclick?" in url or "/aclk?" in url:
        return False
    return not AD_MARKS & {key.lower() for key, _ in parse_qsl(urlsplit(url).query)}


class SearchEngine:
    """Tries each engine in turn. One that fails is rested for the whole run."""

    def __init__(self, sleep=time.sleep):
        self.sleep = sleep
        self.resting = set()

    def __call__(self, query: str, limit: int = 7) -> list[dict]:
        """Return a list of {title, url, snippet}. Empty means nothing was found."""
        for engine in ENGINES:
            if engine in self.resting:
                continue
            # The last engine often fails for a moment, so it gets more tries.
            waits = (2, 4) if engine == ENGINES[-1] else ()
            results = self._ask(engine, query, limit)
            for wait in waits:
                if results:
                    break
                self.sleep(wait)
                results = self._ask(engine, query, limit)
            if results:
                return results
            if engine != ENGINES[-1]:
                self.resting.add(engine)
        return []

    def _ask(self, engine, query, limit) -> list[dict]:
        try:
            found = DDGS(timeout=10).text(query, max_results=limit, backend=engine)
        except Exception:  # the library raises many kinds; all mean "no results"
            return []
        return [
            {"title": r.get("title", ""), "url": r.get("href", ""), "snippet": r.get("body", "")}
            for r in found
            if usable(str(r.get("href", "")))
        ]
