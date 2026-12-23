"""The loop: ask the model, run its tool, repeat, then check the answer."""

import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime

from . import config, prompts
from .citations import CITE, Check, check_answer, closest
from .extract import looks_like_instructions
from .llm import ModelProblem
from .parsing import parse
from .tools import Lead, tidy_url


@dataclass
class Source:
    """A page that was really opened in this run."""

    number: int
    title: str
    url: str
    text: str


@dataclass
class Run:
    """Everything that happens while answering one question."""

    question: str
    model: str
    max_rounds: int = config.MAX_ROUNDS
    earlier: list[dict] = field(default_factory=list)  # earlier questions in follow-up mode
    started: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    fence: str = field(default_factory=lambda: secrets.token_hex(4))
    status: str = "unfinished"  # answered, partly confirmed, unfinished or stopped
    problem: str = ""
    seconds: float = 0
    rounds: int = 0
    good_calls: int = 0
    sources: list[Source] = field(default_factory=list)
    leads: dict[str, Lead] = field(default_factory=dict)  # R1, R2, ...
    used_leads: set[str] = field(default_factory=set)
    seen: set[tuple] = field(default_factory=set)
    history: list[str] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    answer: str = ""
    unconfirmed: list[str] = field(default_factory=list)

    def missing(self) -> str:
        """What is still needed before an answer is allowed. Empty means ready."""
        needs = []
        calls = config.MIN_TOOL_CALLS - self.good_calls
        if calls > 0:
            needs.append(f"{calls} more tool call{'s' if calls > 1 else ''}")
        if len(self.sources) < config.MIN_PAGES:
            needs.append("at least one full page read")
        return " and ".join(needs)

    def add_leads(self, leads: list[Lead]) -> None:
        known = {tidy_url(lead.url) for lead in self.leads.values()}
        for lead in leads:
            if tidy_url(lead.url) not in known:
                known.add(tidy_url(lead.url))
                self.leads[f"R{len(self.leads) + 1}"] = lead


class Agent:
    def __init__(self, model, tools, display):
        self.model = model
        self.tools = tools
        self.display = display

    def run(self, run: Run) -> Run:
        clock = time.monotonic()
        # Addresses the person typed may be opened, like search results.
        run.add_leads([Lead(u, u) for u in re.findall(r"https?://[^\s<>\"')]+", run.question)])
        self.display.start(run)
        try:
            self._loop(run)
        except ModelProblem as exc:
            run.problem = str(exc)
            if not run.answer:
                run.status = "stopped"
        run.seconds = round(time.monotonic() - clock, 1)
        self.display.finish(run)
        return run

    def _loop(self, run: Run) -> None:
        feedback, best, drafts, stuck = "", None, 0, 0
        for number in range(1, run.max_rounds + 1):
            run.rounds = number
            messages = [
                {"role": "system", "content": prompts.system_prompt(run.fence)},
                {
                    "role": "user",
                    "content": prompts.round_message(run, feedback, run.max_rounds - number + 1),
                },
            ]
            with self.display.thinking(number, run):
                reply = self.model.chat(messages, temperature=min(0.1 + 0.2 * stuck, 0.9))
            action = parse(reply)

            if action.kind == "tool":
                feedback = self._use_tool(run, action, reply)
            elif action.kind == "unclear":
                feedback = prompts.format_reminder(action.tool)
                note = "left out the ARGS line" if action.tool else "no usable tool call"
                self._record(run, reply, "unclear", action.tool, note=f"{note}, asking again")
            elif run.missing():
                feedback = f"NOT YET. You still need {run.missing()} before you may answer."
                self._record(run, reply, "too early", note=f"Not yet: still needs {run.missing()}")
            else:
                check = check_answer(action.value, {s.number: s.text for s in run.sources})
                drafts += 1
                if best is None or _quality(check) > _quality(best):
                    best = check
                self._record_check(run, reply, check)
                if check.ok:
                    self._accept(run, check, "answered")
                    return self._compare(run, check)
                if drafts >= config.MAX_DRAFTS:
                    break
                feedback = _what_to_fix(check, run)
            # The same picture brings the same reply, so vary it more each wasted round.
            wasted = run.steps[-1]["outcome"] in ("repeat", "unclear", "refused", "too early")
            stuck = stuck + 1 if wasted else 0
        if best is not None:
            self._accept(run, best, "partly confirmed")
            self._compare(run, best)

    # ---------- tools ----------

    def _use_tool(self, run: Run, action, reply: str) -> str:
        """Run one tool call and return a message for the model."""
        name, value = action.tool, action.value
        label = ""
        if name not in self.tools.by_name:
            self._record(run, reply, "unclear", name, value, "there is no such tool")
            return f"There is no tool called {name}. Use one of: {', '.join(self.tools.by_name)}."
        if name == "read_full_page":
            label = self._find_lead(run, value)
            if not label:
                self._record(run, reply, "refused", name, value, "not one of the search results")
                return "You can only open results found in this run. Use a label from the list, such as R1."
            value = run.leads[label].url

        if self._is_repeat(run, name, value):
            self._record(run, reply, "repeat", name, value, "already done, told to look elsewhere")
            return prompts.look_elsewhere(run, name)

        with self.display.working(name):
            result = self.tools.run(name, value)
        if label:
            run.used_leads.add(label)
        shown = f"{label} {value[:80]}" if label else f'"{value}"'
        run.history.append(f"- {name} {shown}: {'ok' if result.ok else 'failed'}")
        if not result.ok:
            self._record(run, reply, "failed", name, value, result.note)
            return f"That did not work ({result.note}), so it does not count. Try something else."

        note = result.note
        if result.page:
            page = result.page
            if any(tidy_url(s.url) == tidy_url(page["url"]) for s in run.sources):
                self._record(run, reply, "repeat", name, value, "led to a page already opened")
                return "That address leads to a page you already opened. Open a different one."
            source = Source(len(run.sources) + 1, page["title"], page["url"], page["text"])
            run.sources.append(source)
            warning = ""
            if looks_like_instructions(source.text):
                warning = "has text aimed at an AI, treated as plain text: "
            note = f"opened as [{source.number}] {warning}{note}"
        run.add_leads(result.leads)
        run.good_calls += 1
        self._record(run, reply, "ok", name, value, note)
        return ""

    def _is_repeat(self, run: Run, name: str, value: str) -> bool:
        if name == "read_full_page":
            key = (name, tidy_url(value))
        else:  # the same words in another order are still the same search
            key = (name, *sorted(set(re.findall(r"\w+", value.lower()))))
        if key in run.seen:
            return True
        run.seen.add(key)
        return False

    @staticmethod
    def _find_lead(run: Run, value: str) -> str:
        """Match a label or an address to something a search really found.

        This also stops a hostile page from sending the agent to an address of
        its choosing.
        """
        label = re.match(r"^\W*(R\d+)\b", value, re.IGNORECASE)
        if label and label.group(1).upper() in run.leads:
            return label.group(1).upper()
        for name, lead in run.leads.items():
            if tidy_url(lead.url) == tidy_url(value):
                return name
        return ""

    # ---------- answers ----------

    @staticmethod
    def _accept(run: Run, check: Check, status: str) -> None:
        lines: dict[int, list[str]] = {}
        for s in check.passed:
            lines.setdefault(s.line, []).append(s.text)
        run.unconfirmed = check.unconfirmed + [
            f"{CITE.sub('', s.text).replace(' .', '.').strip()} ({s.problem})" for s in check.failed
        ]
        confirmed = any(s.cites for s in check.passed)
        run.answer = "\n\n".join(" ".join(line) for line in lines.values()) if confirmed else ""
        run.status = status

    def _compare(self, run: Run, check: Check) -> None:
        """Use one more round to look for pages that contradict the finished answer.

        Each sentence is held against the nearest passage of every opened page,
        with one short question to the model each time.
        """
        if not run.answer or run.rounds >= run.max_rounds:
            return
        run.rounds += 1
        disagreements, compared = [], 0
        with self.display.thinking(run.rounds, run):
            for sentence in [s for s in check.passed if s.cites]:
                for source in run.sources:
                    passage, line, nearness = closest(source.text, sentence.text)
                    if nearness < 0.4:
                        continue  # this page is about something else
                    compared += 1
                    if not self._contradicts(sentence.text, passage):
                        continue
                    if source.number in sentence.cites:
                        sentence.problem = f"source [{source.number}] seems to say the opposite"
                        break
                    marks = "".join(f"[{n}]" for n in sentence.cites)
                    claim = CITE.sub("", sentence.text).replace(" .", ".").strip()
                    disagreements.append(
                        f'Sources disagree: "{claim}" {marks}, but [{source.number}] may say '
                        f'otherwise: "{line[:300]}"'
                    )
        removed = len([s for s in check.failed if "seems to say the opposite" in s.problem])
        if removed:
            self._accept(run, check, "partly confirmed")
        if disagreements and run.answer:
            run.answer += "\n\n" + "\n\n".join(disagreements)
        note = f"possible disagreements: {len(disagreements)} (in {compared} comparisons)"
        if removed:
            note += f", sentences set aside: {removed}"
        self._record(run, "", "compared", note=note, disagreements=disagreements)

    def _contradicts(self, sentence: str, passage: str) -> bool:
        claim = CITE.sub("", sentence).replace(" .", ".").strip()
        ask = prompts.COMPARE_ASK.format(passage=" ".join(passage.split()), claim=claim)
        reply = self.model.chat(
            [{"role": "system", "content": prompts.COMPARE}, {"role": "user", "content": ask}],
            temperature=0.0,
        )
        return reply.strip(" *.\n").upper().startswith("CONTRADICT")

    # ---------- the log ----------

    def _record(self, run, reply, outcome, tool="", value="", note="", **extra) -> None:
        step = {
            "round": run.rounds, "outcome": outcome, "tool": tool, "input": value, "note": note,
            "tool_calls_counted": run.good_calls, "pages_opened": len(run.sources), **extra,
            "model_reply": reply,
        }
        run.steps.append(step)
        self.display.step(run, step)

    def _record_check(self, run, reply, check: Check) -> None:
        cited = [s for s in check.sentences if s.cites]
        if check.ok:
            note = f"all {len(cited)} cited sentences passed the check"
        elif not check.sentences:
            note = "no statements to check"
        else:
            note = f"{len(check.failed)} of {len(check.sentences)} sentences failed the check"
        sentences = [
            {"text": s.text, "sources": s.cites, "problem": s.problem} for s in check.sentences
        ]
        self._record(run, reply, "answered" if check.ok else "check failed", note=note, sentences=sentences)


def _quality(check: Check) -> tuple[int, int]:
    """More confirmed sentences is better, then fewer failed ones."""
    return len(check.passed), -len(check.failed)


def _what_to_fix(check: Check, run: Run) -> str:
    numbers = ", ".join(f"[{s.number}]" for s in run.sources)
    lines = [f"YOUR LAST ANSWER FAILED THE CHECK. You can only cite {numbers}. Problems:"]
    lines += [f'- "{s.text}" -> {s.problem}' for s in check.failed]
    if check.passed:
        lines += ["These sentences were fine, keep them:"] + [f"- {s.text}" for s in check.passed]
    lines.append(
        "Write FINAL_ANSWER again. Fix each problem using what the source really says, "
        "or drop the sentence, or open another page first."
    )
    return "\n".join(lines)
