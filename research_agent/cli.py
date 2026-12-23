"""The `research` command."""

import argparse
import sys
from pathlib import Path

from . import __version__, config, reports
from .agent import Agent, Run
from .cache import Cache
from .display import Display
from .extract import one_line
from .llm import ModelProblem, OllamaModel
from .search import SearchEngine
from .tools import Lead, Tools
from .web import Web


def rounds(text: str) -> int:
    if text.isdigit() and config.MIN_ROUNDS <= int(text) <= config.MAX_ROUNDS:
        return int(text)
    raise argparse.ArgumentTypeError(
        f"must be a whole number from {config.MIN_ROUNDS} to {config.MAX_ROUNDS}"
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="research",
        description="Research a question with a local model and checked citations.",
    )
    p.add_argument("question", nargs="+", help='what you want to know, e.g. "How do magnets work?"')
    p.add_argument("-f", "--follow-up", action="store_true", help="ask more about your last question")
    p.add_argument("-m", "--model", default=config.DEFAULT_MODEL, help="Ollama model (default: %(default)s)")
    p.add_argument("-o", "--output", type=Path, default=Path("research-runs"), metavar="FOLDER",
                   help="where reports are saved (default: %(default)s)")
    p.add_argument("-r", "--rounds", type=rounds, default=config.MAX_ROUNDS, metavar="N",
                   help=f"most rounds to use, {config.MIN_ROUNDS} to {config.MAX_ROUNDS} (default: %(default)s)")
    p.add_argument("-q", "--quiet", action="store_true", help="show only the answer and its sources")
    p.add_argument("--no-cache", action="store_true", help="do not reuse pages from the last 24 hours")
    p.add_argument("--allow-reader", action="store_true",
                   help="if a page cannot be read here, send its address to r.jina.ai (off by default)")
    p.add_argument("--save-svg", type=Path, metavar="FILE", help="save the terminal view as a picture")
    p.add_argument("--version", action="version", version=__version__)
    return p


def main(argv=None, model=None, tools=None) -> int:
    """Returns 0 for a checked answer, 1 for anything less, 2 if it could not start.

    Tests pass in a fake model and fake tools.
    """
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # older Windows terminals
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    question = one_line(" ".join(args.question), 1000)
    if not question:
        return _say("Please type a question, for example: research \"How do magnets work?\"")

    run = Run(question, args.model, args.rounds)
    if args.follow_up:
        last = reports.load_last(args.output)
        if last is None:
            return _say(f"There is no earlier answer in '{args.output}' to follow up. Ask a question first.")
        run.earlier = (last.get("earlier") or [])[-2:] + [
            {"question": last["question"], "answer": last["answer"]}
        ]
        # Earlier pages can be opened again, but must be opened again to be cited.
        run.add_leads([Lead(s["title"], s["url"]) for s in last["sources"]])

    try:
        if model is None:
            model = OllamaModel(args.model)
            model.check()
    except ModelProblem as exc:
        return _say(str(exc))

    if tools is None:
        cache = Cache(None if args.no_cache else args.output / ".cache")
        tools = Tools(Web(), SearchEngine(), cache, args.allow_reader)
    display = Display(quiet=args.quiet, record=args.save_svg is not None)
    try:
        Agent(model, tools, display).run(run)
    except KeyboardInterrupt:
        return _say("\nStopped. Nothing was saved.")

    try:
        display.saved(reports.save(run, args.output))
        if args.save_svg:
            display.save_svg(args.save_svg)
    except OSError as exc:
        return _say(f"Could not save the report: {exc.strerror}")
    return 0 if run.status == "answered" else 1


def _say(message: str) -> int:
    print(message, file=sys.stderr)
    return 2
