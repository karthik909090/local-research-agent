"""Fetches pages safely: public addresses only, with time, size and retry limits."""

import ipaddress
import json
import socket
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import NewConnectionError
from urllib3.util.connection import create_connection

from . import config


class WebError(Exception):
    """A page could not be fetched. The message is safe to show."""


class BlockedAddress(WebError):
    """The address is local, private or otherwise not allowed."""


@dataclass
class Fetched:
    url: str  # where we ended up after redirects
    body: bytes
    content_type: str


# ---------- which addresses are allowed ----------

NAT64 = ipaddress.ip_network("64:ff9b::/96")


def is_public(address: str) -> bool:
    """True only for ordinary internet addresses."""
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6:
        # Some IPv6 addresses carry an IPv4 address inside. Judge that one.
        inner = ip.ipv4_mapped or ip.sixtofour
        if ip in NAT64:
            inner = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if inner is not None:
            return is_public(str(inner))
        if ip.teredo:
            return False
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def check_url(url: str) -> None:
    """Refuse anything that is not a plain public web link."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise BlockedAddress("that is not a valid web address") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise BlockedAddress("only http and https addresses are allowed")
    if parts.username or parts.password:
        raise BlockedAddress("addresses containing a login are not allowed")
    if port not in (None, 80, 443):
        raise BlockedAddress("only the normal web ports are allowed")


def public_addresses(host: str, port: int) -> list[str]:
    """Look a name up, and refuse it if any answer is a private address."""
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise WebError(f"could not find {host}") from None
    addresses = list(dict.fromkeys(item[4][0] for item in found))
    if not addresses or not all(is_public(a) for a in addresses):
        raise BlockedAddress("local and private network addresses are blocked")
    return addresses


class _PublicOnly:
    """Connects to the exact address that was checked.

    Checking a name and then letting the library look it up again would leave a
    gap: the second lookup could return a private address.
    """

    def _new_conn(self):
        error = None
        for address in public_addresses(self._dns_host, self.port):
            try:
                return create_connection(
                    (address, self.port), self.timeout, socket_options=self.socket_options
                )
            except OSError as exc:
                error = exc
        raise NewConnectionError(self, f"could not connect: {error}")


class _Http(_PublicOnly, HTTPConnection):
    pass


class _Https(_PublicOnly, HTTPSConnection):
    pass


class _HttpPool(HTTPConnectionPool):
    ConnectionCls = _Http


class _HttpsPool(HTTPSConnectionPool):
    ConnectionCls = _Https


class PublicOnlyAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {"http": _HttpPool, "https": _HttpsPool}


# ---------- fetching ----------

TRY_AGAIN = {429, 502, 503, 504}


class Web:
    """The only part of the program that opens web pages."""

    def __init__(self, sleep=time.sleep):
        self.sleep = sleep
        self.session = requests.Session()
        self.session.trust_env = False  # a proxy would bypass the address check
        self.session.mount("http://", PublicOnlyAdapter())
        self.session.mount("https://", PublicOnlyAdapter())

    def get(self, url: str, params=None, kinds=("text/", "application/xhtml")) -> Fetched:
        """Fetch one address, trying again if the failure looks temporary."""
        for attempt in range(config.RETRIES + 1):
            last_try = attempt == config.RETRIES
            try:
                return self._get_once(url, params, kinds)
            except _Temporary as exc:
                if last_try:
                    raise WebError(str(exc)) from None
                self.sleep(exc.wait or 1 + attempt)
        raise WebError("could not fetch the page")

    def get_json(self, url: str, params=None):
        fetched = self.get(url, params, kinds=("application/json", "text/json"))
        try:
            return json.loads(fetched.body)
        except ValueError:
            raise WebError("the site sent an unreadable reply") from None

    def _get_once(self, url, params, kinds) -> Fetched:
        deadline = time.monotonic() + config.TOTAL_TIMEOUT
        for _ in range(config.MAX_REDIRECTS + 1):
            check_url(url)
            try:
                with self.session.get(
                    url,
                    params=params,
                    headers={"User-Agent": config.USER_AGENT, "Accept-Language": "en"},
                    timeout=(config.CONNECT_TIMEOUT, config.READ_TIMEOUT),
                    allow_redirects=False,  # so every hop is checked
                    stream=True,
                ) as reply:
                    if reply.is_redirect:
                        url, params = urljoin(reply.url, reply.headers["location"]), None
                        continue
                    return self._read(reply, kinds, deadline)
            except requests.Timeout:
                raise _Temporary("the site took too long to answer") from None
            except requests.RequestException:
                raise _Temporary("could not connect to the site") from None
        raise WebError("too many redirects")

    def _read(self, reply, kinds, deadline) -> Fetched:
        if reply.status_code in TRY_AGAIN:
            wait = reply.headers.get("retry-after", "")
            raise _Temporary(
                f"the site answered with error {reply.status_code}",
                min(int(wait), 5) if wait.isdigit() else None,
            )
        if reply.status_code != 200:
            raise WebError(f"the site answered with error {reply.status_code}")
        content_type = reply.headers.get("content-type", "").lower()
        if not content_type.startswith(tuple(kinds)):
            raise WebError(f"cannot read this type of file ({content_type[:40] or 'unknown'})")
        body = bytearray()
        for chunk in reply.iter_content(16_384):
            body += chunk
            if len(body) > config.MAX_BYTES:
                raise WebError("the page is too large")
            if time.monotonic() > deadline:
                raise WebError("the page took too long to load")
        return Fetched(reply.url, bytes(body), content_type)


class _Temporary(Exception):
    """Worth trying again."""

    def __init__(self, message, wait=None):
        super().__init__(message)
        self.wait = wait
