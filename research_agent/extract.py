"""Turns a web page into plain text on this computer."""

import logging
import re
import unicodedata
import warnings

warnings.filterwarnings("ignore", message="SOCKS support")  # not used here
import trafilatura  # noqa: E402

from . import config

logging.getLogger("trafilatura").setLevel(logging.CRITICAL)  # we report problems ourselves


def clean(text: str) -> str:
    """Remove control codes and invisible characters.

    They can hide instructions from a human reader, or change how a terminal
    behaves when the text is printed.
    """
    kept = (c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cs"))
    return "".join(kept)


def one_line(text: str, limit: int = 200) -> str:
    """Clean text squeezed onto one line."""
    text = re.sub(r"\s+", " ", clean(text or "")).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def page_text(html: bytes) -> tuple[str, str]:
    """Return (title, main text) of a page. Both may be empty."""
    text = trafilatura.extract(html, include_comments=False, include_tables=True) or ""
    if len(text) < config.MIN_PAGE_CHARS:
        text = trafilatura.html2txt(html) or ""  # simpler method for unusual pages
    try:
        found = trafilatura.extract_metadata(html)
        title = found.title if found else ""
    except Exception:  # a broken title should not lose the page
        title = ""
    return one_line(title or "", 120), clean(text)[: config.MAX_PAGE_CHARS].strip()


INSTRUCTION_LIKE = re.compile(
    r"(ignore|disregard|forget)\s+(all\s+|any\s+)?(your\s+|the\s+)?(previous|prior|above|earlier)"
    r"\s+(instructions|prompts?|rules)|system prompt|you are an? (ai|language model)|FINAL_ANSWER",
    re.IGNORECASE,
)


def looks_like_instructions(text: str) -> bool:
    """Spot text that seems to be talking to an AI. Used only to warn the reader."""
    return bool(INSTRUCTION_LIKE.search(text))
