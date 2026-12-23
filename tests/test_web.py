"""Safe fetching: blocked addresses, limits, retries, redirects."""

import socket

import pytest
import requests

from research_agent import config, web
from research_agent.web import BlockedAddress, Web, WebError, check_url, is_public


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.5", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1",
    "0.0.0.0", "224.0.0.1", "255.255.255.255", "::1", "fe80::1%eth0", "fc00::1",
    "::ffff:127.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::",
])
def test_private_addresses_are_not_public(address):
    assert not is_public(address)


def test_ordinary_addresses_are_public():
    assert is_public("93.184.215.14") and is_public("2606:4700::1111")


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "ftp://site.example/x", "http://me:pw@site.example/",
    "http://site.example:11434/api", "http://", "nonsense",
])
def test_odd_links_are_refused(url):
    with pytest.raises(BlockedAddress):
        check_url(url)


def names(monkeypatch, *answers):
    """Make name lookups return these addresses, one list per lookup."""
    queue = list(answers)

    def lookup(host, port, **kwargs):
        found = queue.pop(0) if len(queue) > 1 else queue[0]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in found]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)


def test_a_name_that_leads_home_is_blocked(monkeypatch):
    names(monkeypatch, ["127.0.0.1"])
    with pytest.raises(BlockedAddress):
        Web().get("http://innocent.example/")


def test_one_private_answer_is_enough_to_block(monkeypatch):
    names(monkeypatch, ["93.184.215.14", "192.168.0.10"])
    with pytest.raises(BlockedAddress):
        Web().get("https://innocent.example/")


def test_it_connects_to_the_address_it_checked(monkeypatch):
    """A second lookup that returns a private address must not matter."""
    names(monkeypatch, ["93.184.215.14"], ["127.0.0.1"])
    used = []

    def connect(address, *args, **kwargs):
        used.append(address[0])
        raise OSError("stop here")

    monkeypatch.setattr(web, "create_connection", connect)
    monkeypatch.setattr(config, "RETRIES", 0)
    with pytest.raises(WebError):
        Web().get("http://site.example/")
    assert used == ["93.184.215.14"]


class Reply:
    def __init__(self, status=200, body=b"hello", headers=None, url="https://site.example/"):
        self.status_code, self.body, self.url = status, body, url
        self.headers = requests.structures.CaseInsensitiveDict(
            {"content-type": "text/html", **(headers or {})}
        )

    is_redirect = property(lambda self: "location" in self.headers)
    __enter__ = lambda self: self
    __exit__ = lambda self, *args: None

    def iter_content(self, size):
        for start in range(0, len(self.body), size):
            yield self.body[start : start + size]


def web_with(*replies):
    waits, asked, queue = [], [], list(replies)
    page = Web(sleep=waits.append)

    def get(url, **kwargs):
        asked.append(url)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    page.session.get = get
    return page, waits, asked


def test_temporary_problems_are_tried_again():
    page, waits, _ = web_with(Reply(503), requests.ConnectTimeout(), Reply())
    assert page.get("https://site.example/").body == b"hello"
    assert len(waits) == 2


def test_it_waits_as_asked_but_never_long():
    page, waits, _ = web_with(Reply(429, headers={"retry-after": "3600"}), Reply())
    page.get("https://site.example/")
    assert waits == [5]


def test_it_gives_up_after_three_tries():
    page, _, asked = web_with(*[Reply(503)] * 5)
    with pytest.raises(WebError, match="503"):
        page.get("https://site.example/")
    assert len(asked) == 3


def test_a_refusal_is_not_retried():
    page, _, asked = web_with(Reply(403), Reply())
    with pytest.raises(WebError, match="403"):
        page.get("https://site.example/")
    assert len(asked) == 1


def test_large_pages_and_other_files_are_refused():
    page, _, _ = web_with(Reply(body=b"x" * (config.MAX_BYTES + 1)))
    with pytest.raises(WebError, match="too large"):
        page.get("https://site.example/")
    page, _, _ = web_with(Reply(headers={"content-type": "application/pdf"}))
    with pytest.raises(WebError, match="type of file"):
        page.get("https://site.example/")


def test_redirects_are_followed_but_checked():
    page, _, asked = web_with(Reply(302, headers={"location": "/new"}), Reply(url="https://site.example/new"))
    assert page.get("https://site.example/").url.endswith("/new")
    page, _, asked = web_with(Reply(302, headers={"location": "http://localhost:11434/"}), Reply())
    with pytest.raises(BlockedAddress):
        page.get("https://site.example/")
    assert len(asked) == 1


def test_endless_redirects_stop():
    page, _, _ = web_with(*[Reply(302, headers={"location": "/again"})] * 10)
    with pytest.raises(WebError, match="redirects"):
        page.get("https://site.example/")
