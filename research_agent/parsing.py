"""Works out what the model asked for."""

import json
import re
from dataclasses import dataclass

TOOL = re.compile(r"TOOL\s*:[\s*`\"]*(\w+)", re.IGNORECASE)
ARGS = re.compile(r"ARGS\s*:[\s*`]*(\{.*?\})", re.IGNORECASE | re.DOTALL)
ANSWER = re.compile(r"\**\s*FINAL[_ ]ANSWER\s*\**\s*:?\s*\**", re.IGNORECASE)
QUOTED = re.compile(r"[\"“]([^\"“”\n]{2,300})[\"”]")


@dataclass
class Action:
    kind: str  # "tool", "answer" or "unclear"
    tool: str = ""  # also set when a tool was named without its ARGS line
    value: str = ""  # the search words, the page, or the answer text


def parse(reply: str) -> Action:
    """Read the first thing the model asked for and ignore anything after it."""
    tool, answer = TOOL.search(reply), ANSWER.search(reply)
    if tool and (not answer or tool.start() < answer.start()):
        value = _argument(reply[tool.end():])
        return Action("tool" if value else "unclear", tool.group(1).lower(), value)
    if answer and reply[answer.end():].strip():
        return Action("answer", value=reply[answer.end():].strip())
    if re.search(r"\[\d+\]", reply):  # an answer without its label
        return Action("answer", value=reply.strip())
    return Action("unclear")


def _argument(text: str) -> str:
    """The single argument, from tidy JSON or the first quoted words."""
    found = ARGS.search(text)
    if found:
        try:
            values = json.loads(found.group(1))
            value = values.get("query") or values.get("url") or next(iter(values.values()), "")
            return " ".join(str(value).split())[:300]
        except (ValueError, AttributeError):
            pass
    pieces = [q for q in QUOTED.findall(text) if q.lower() not in ("query", "url")]
    return " ".join(pieces[0].split()) if pieces else ""
