"""The live view in the terminal."""

import io
import re
from contextlib import nullcontext

from rich._export_format import CONSOLE_SVG_FORMAT
from rich.console import Console, Group
from rich.padding import Padding
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import config

ORANGE = "bold dark_orange"
STYLES = {  # outcome: (label, colour)
    "ok": ("", "green"),
    "failed": ("Failed: ", "red"),
    "repeat": ("Repeat: ", "yellow"),
    "refused": ("Refused: ", "red"),
    "unclear": ("Unclear: ", "yellow"),
    "too early": ("", ORANGE),
    "check failed": ("Check failed: ", ORANGE),
    "answered": ("Checked: ", "green"),
    "compared": ("Compared: ", "green"),
}
STATUS = {
    "answered": ("Answer", "green"),
    "partly confirmed": ("Answer, only partly confirmed", "dark_orange"),
    "unfinished": ("Not finished", "red"),
    "stopped": ("Stopped", "red"),
}


class Display:
    """Prints each round as it happens. Web text is always printed as plain text."""

    def __init__(self, quiet=False, console=None, record=False):
        self.quiet = quiet
        self.console = console or Console()
        # A second, hidden console keeps a copy for the picture.
        self.copy = Console(record=True, width=100, file=io.StringIO()) if record else None

    def _print(self, *items) -> None:
        self.console.print(*items)
        if self.copy:
            self.copy.print(*items)

    def start(self, run) -> None:
        if self.quiet:
            return
        lines = [Text(run.question, style="bold")]
        if run.earlier:
            lines.append(Text(f"Follows on from: {run.earlier[-1]['question']}", style="dim"))
        lines.append(Text(f"{run.model} on this computer, up to {run.max_rounds} rounds", style="dim"))
        self._print(Panel(Group(*lines), title="research", title_align="left", border_style="cyan"))

    def thinking(self, number, run):
        return self._spinner(f"Round {number}/{run.max_rounds}: the model is deciding...")

    def working(self, tool):
        return self._spinner(f"Running {tool}...")

    def _spinner(self, text):
        if self.quiet or not self.console.is_terminal:
            return nullcontext()
        return self.console.status(Text(text, style="cyan"))

    def step(self, run, step) -> None:
        """One round: number, tool, query and count, then a one-line note."""
        if self.quiet:
            return
        label, style = STYLES[step["outcome"]]
        count = min(step["tool_calls_counted"], config.MIN_TOOL_CALLS)
        dots = "●" * count + "○" * (config.MIN_TOOL_CALLS - count)
        row = Table.grid(expand=True, padding=(0, 1))
        row.add_column(width=6)
        row.add_column(width=16)
        row.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
        row.add_column(width=8, justify="right", no_wrap=True)
        row.add_row(
            Text(f"{step['round']}/{run.max_rounds}", style="dim"),
            Text(step_name(step), style="bold cyan"),
            Text(step["input"].removeprefix("https://").removeprefix("www.")),
            Text(f"{dots} {count}/{config.MIN_TOOL_CALLS}", style="cyan"),
        )
        note = Text(label + step["note"], style=style)
        self._print(row, Padding(note, (0, 0, 0, 24)))

    def finish(self, run) -> None:
        title, style = STATUS[run.status]
        body = [Text(run.answer or no_answer(run))]
        if run.unconfirmed:
            body += [Text("\nCould not confirm:", style=ORANGE)]
            body += [Text(f"- {item}") for item in run.unconfirmed]
        if run.sources:
            body += [Text("\nSources opened:", style="bold")]
            body += [Text(f"[{s.number}] {s.title}\n    {s.url}", style="dim") for s in run.sources]
        if self.quiet:
            self._print(*body)
            return
        self._print(Panel(Group(*body), title=title, title_align="left", border_style=style))
        self._print(
            Text(f"{run.rounds} rounds, {pages_read(run)}, {run.seconds:.0f} seconds", "dim")
        )

    def saved(self, folder) -> None:
        if not self.quiet:
            self.console.print(Text(f"Saved in {folder}", style="dim"))

    def save_svg(self, path) -> None:
        # Drop the web font, so the picture loads nothing from elsewhere.
        template = re.sub(r"@font-face\s*{{.*?}}", "", CONSOLE_SVG_FORMAT, flags=re.DOTALL)
        svg = self.copy.export_svg(title="research", code_format=template)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(svg, encoding="utf-8")


def step_name(step) -> str:
    return step["tool"] or {"unclear": "?", "compared": "compare"}.get(step["outcome"], "answer")


def pages_read(run) -> str:
    return "1 page read" if len(run.sources) == 1 else f"{len(run.sources)} pages read"


def no_answer(run) -> str:
    if run.status == "stopped":
        return run.problem
    if run.status == "unfinished":
        return f"No answer after {run.rounds} rounds. It never got as far as an answer it was allowed to give."
    return "Nothing in the answer could be confirmed from the pages opened."
