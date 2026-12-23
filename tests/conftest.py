"""Fake model, fake web and fake search. No test can reach the internet."""

import io
import socket

import pytest
from rich.console import Console

from research_agent.agent import Agent, Run
from research_agent.cache import Cache
from research_agent.display import Display
from research_agent.tools import Tools
from research_agent.web import Fetched, WebError

BASIL = "https://plants.example/basil"
HERBS = "https://herbs.example/care"
PAGES = {
    BASIL: "Basil needs six hours of sunlight each day. Water the soil when the top feels dry. "
    "Pinch off flower buds so the plant keeps growing leaves. Keep basil away from cold windows, "
    "because the leaves turn black below ten degrees.",
    HERBS: "Basil grows best with eight hours of sunlight. Use a pot with drainage holes in the base. "
    "Soggy soil makes the roots rot, so empty the saucer after watering your herbs. "
    "Feed the plant once a month in summer.",
}


@pytest.fixture(autouse=True)
def no_internet(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


class FakeModel:
    """Gives prepared replies in order and remembers what it was shown."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.shown = []
        self.temperatures = []

    def chat(self, messages, temperature=0.1):
        self.shown.append(messages)
        self.temperatures.append(temperature)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply


class FakeWeb:
    def __init__(self, pages=PAGES):
        self.pages = pages
        self.visits = []

    def get(self, url, params=None, kinds=()):
        self.visits.append(url)
        if url not in self.pages:
            raise WebError("the site answered with error 404")
        body = f"<html><head><title>Page about {url.split('/')[-1]}</title></head><body><article>"
        body += "".join(f"<p>{line}</p>" for line in self.pages[url].split("\n"))
        return Fetched(url, (body + "</article></body></html>").encode(), "text/html")

    def get_json(self, url, params=None):
        self.visits.append(url)
        raise WebError("the site answered with error 403")


def fake_engine(query, limit=7):
    if "nothing" in query:
        return []
    return [
        {"title": "Basil care", "url": BASIL, "snippet": "How to grow basil"},
        {"title": "Herb care", "url": HERBS, "snippet": "Growing herbs"},
        {"title": "Gone", "url": "https://gone.example/x", "snippet": "A missing page"},
    ]


def search(query, tool="web_search"):
    return f'TOOL: {tool}\nARGS: {{"query": "{query}"}}'


def read(label):
    return f'TOOL: read_full_page\nARGS: {{"url": "{label}"}}'


# Four good calls: two searches and two pages.
READY = [search("basil care"), read("R1"), search("basil watering"), read("R2")]


@pytest.fixture
def go():
    """Run the agent with prepared replies. Returns (run, model, web, screen text)."""

    def start(*replies, question="How do I keep basil alive?", rounds=15, engine=fake_engine, pages=PAGES):
        model, web = FakeModel(*replies), FakeWeb(pages)
        screen = io.StringIO()
        display = Display(console=Console(file=screen, width=120, color_system=None))
        tools = Tools(web, engine, Cache(None))
        run = Agent(model, tools, display).run(Run(question, "fake", rounds))
        return run, model, web, screen.getvalue()

    return start
