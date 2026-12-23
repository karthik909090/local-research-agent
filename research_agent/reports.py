"""Saves a run as Markdown, HTML and JSON, and loads the last one for follow-ups."""

import json
import re
from dataclasses import asdict
from datetime import datetime
from html import escape
from pathlib import Path

from .display import no_answer, pages_read, step_name

LABELS = {
    "answered": "Every citation passed the check",
    "partly confirmed": "Only partly confirmed",
    "unfinished": "Not finished",
    "stopped": "Stopped early",
}


def save(run, folder: Path) -> Path:
    """Write report.md, report.html and log.json into a new folder."""
    slug = re.sub(r"[^a-z0-9]+", "-", run.question.lower()).strip("-")[:40].strip("-")
    base = f"{datetime.now():%Y-%m-%d_%H%M%S}_{slug or 'question'}"
    target, extra = folder / base, 2
    while target.exists():
        target, extra = folder / f"{base}-{extra}", extra + 1
    target.mkdir(parents=True)
    (target / "report.md").write_text(markdown(run), encoding="utf-8")
    (target / "report.html").write_text(html(run), encoding="utf-8")
    (target / "log.json").write_text(
        json.dumps(log(run), indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return target


def log(run) -> dict:
    """Every step, plus what each source was. Page text itself is not stored."""
    return {
        "question": run.question, "status": run.status, "problem": run.problem,
        "model": run.model, "started": run.started, "seconds": run.seconds,
        "rounds": run.rounds, "max_rounds": run.max_rounds,
        "tool_calls_counted": run.good_calls, "answer": run.answer,
        "unconfirmed": run.unconfirmed,
        "sources": [
            {"number": s.number, "title": s.title, "url": s.url, "characters": len(s.text)}
            for s in run.sources
        ],
        "earlier": run.earlier,
        "search_results": {label: asdict(lead) for label, lead in run.leads.items()},
        "steps": run.steps,
    }


def load_last(folder: Path) -> dict | None:
    """The newest run in the folder that has an answer."""
    for path in sorted(folder.glob("*/log.json"), key=lambda p: p.parent.name, reverse=True):
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved["answer"] and saved["question"]:
                return saved
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None


def _facts(run) -> str:
    return (
        f"{LABELS[run.status]}. {run.rounds} rounds, {pages_read(run)}, "
        f"{run.seconds:.0f} seconds, {run.model}, {run.started[:16].replace('T', ' ')}"
    )


# ---------- Markdown ----------


def _md(text: str) -> str:
    """Stop web text from turning into links, images or HTML in the report."""
    return re.sub(r"([\\`*_<>|#]|!(?=\[)|\](?=\())", r"\\\1", text)


def markdown(run) -> str:
    lines = [f"# {_md(run.question)}", "", f"*{_facts(run)}*", "", _md(run.answer or no_answer(run)), ""]
    if run.unconfirmed:
        lines += ["## Could not confirm", ""] + [f"- {_md(u)}" for u in run.unconfirmed] + [""]
    if run.sources:
        lines += ["## Sources opened", ""]
        lines += [f"{s.number}. {_md(s.title)}  \n   <{s.url}>" for s in run.sources] + [""]
    lines += ["## Steps", "", "| Round | Tool | Input | What happened |", "|---|---|---|---|"]
    lines += [
        f"| {s['round']} | {step_name(s)} | {_md(s['input'])} | {_md(s['note'])} |"
        for s in run.steps
    ]
    return "\n".join(lines) + "\n"


# ---------- HTML ----------

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="referrer" content="no-referrer">
<title>{question}</title>
<style>
:root {{ color-scheme: light dark; --line: #8884; --link: light-dark(#0b57a4, #8ab8f0); --warn: light-dark(#a34700, #ffa657); }}
body {{ font: 17px/1.6 system-ui, sans-serif; max-width: 44rem; margin: 2.5rem auto; padding: 0 1.2rem; }}
h1 {{ font-size: 1.6rem; line-height: 1.25; }}
h2 {{ font-size: 1.1rem; margin-top: 2rem; }}
a {{ color: var(--link); overflow-wrap: anywhere; }}
.facts {{ font-size: .9rem; opacity: .75; }}
.warn {{ border-left: 3px solid var(--warn); padding-left: 1rem; }}
.scroll {{ overflow-x: auto; }}
table {{ border-collapse: collapse; font-size: .9rem; width: 100%; }}
th, td {{ text-align: left; vertical-align: top; padding: .4rem .6rem .4rem 0; border-bottom: 1px solid var(--line); overflow-wrap: anywhere; }}
</style>
</head>
<body>
<h1>{question}</h1>
<p class="facts">{facts}</p>
{answer}
{unconfirmed}
{sources}
<h2>Steps</h2>
<div class="scroll"><table>
<tr><th>Round</th><th>Tool</th><th>Input</th><th>What happened</th></tr>
{steps}
</table></div>
</body>
</html>
"""


def html(run) -> str:
    known = {s.number for s in run.sources}

    def link_cites(text):
        return re.sub(
            r"\[(\d+)\]",
            lambda m: f'<a href="#s{m[1]}">[{m[1]}]</a>' if int(m[1]) in known else m[0],
            escape(text),
        )

    paragraphs = (run.answer or no_answer(run)).split("\n\n")
    unconfirmed = sources = ""
    if run.unconfirmed:
        items = "".join(f"<li>{escape(u)}</li>" for u in run.unconfirmed)
        unconfirmed = f'<div class="warn"><h2>Could not confirm</h2><ul>{items}</ul></div>'
    if run.sources:
        items = "".join(
            f'<li id="s{s.number}">{escape(s.title)}<br><a href="{escape(s.url)}">{escape(s.url)}</a></li>'
            for s in run.sources
        )
        sources = f"<h2>Sources opened</h2><ol>{items}</ol>"
    steps = "\n".join(
        f"<tr><td>{s['round']}</td><td>{escape(step_name(s))}</td>"
        f"<td>{escape(s['input'])}</td><td>{escape(s['note'])}</td></tr>"
        for s in run.steps
    )
    return PAGE.format(
        question=escape(run.question), facts=escape(_facts(run)),
        answer="\n".join(f"<p>{link_cites(p)}</p>" for p in paragraphs),
        unconfirmed=unconfirmed, sources=sources, steps=steps,
    )
