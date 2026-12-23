"""Free web search with no key, using the ddgs library."""

import time

from ddgs import DDGS

ENGINES = ("duckduckgo", "yahoo")  # tried in this order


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
            if str(r.get("href", "")).startswith(("http://", "https://"))
        ]
