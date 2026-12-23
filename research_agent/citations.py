"""Checks an answer against the pages opened in this run.

Three checks, all done by ordinary code:
1. Every sentence that states something names a source.
2. Every source number belongs to a page that was really opened.
3. The numbers and at least half of the main words appear together in one
   passage of that page.

The third is a rough word match. It catches many wrong citations, but it cannot
prove that a page truly supports a sentence.
"""

import re
from dataclasses import dataclass, field

UNCONFIRMED = re.compile(r"^not confirmed\b[:\s-]*", re.IGNORECASE)
CITE = re.compile(r"\[(\d+)\]")
PASSAGE = 700  # characters, about one long paragraph
STEP = 200
WORD_MATCH = 0.5  # share of main words that must be found, counting all cited pages
WORD_MATCH_EACH = 0.25  # and on each cited page alone

COMMON = set(
    "about above after again also although another because been before being below between both "
    "cannot could does doing down during each either enough even every from have having here into "
    "itself just keep like make many more most much must need only other over same should some such "
    "than that their them then there these they this those through under until very well were what "
    "when where which while will with within without would your yours source sources says according".split()
)
NUMBER_WORDS = {
    word: str(number)
    for number, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen twenty".split()
    )
} | {"thirty": "30", "forty": "40", "fifty": "50", "sixty": "60", "hundred": "100"}


@dataclass
class Sentence:
    text: str
    cites: list[int]
    problem: str = ""  # empty means it passed
    line: int = 0  # which line of the answer it came from


@dataclass
class Check:
    sentences: list[Sentence] = field(default_factory=list)
    unconfirmed: list[str] = field(default_factory=list)  # what the model said it could not confirm

    @property
    def passed(self) -> list[Sentence]:
        return [s for s in self.sentences if not s.problem]

    @property
    def failed(self) -> list[Sentence]:
        return [s for s in self.sentences if s.problem]

    @property
    def ok(self) -> bool:
        return any(s.cites for s in self.passed) and not self.failed


def check_answer(text: str, pages: dict[int, str]) -> Check:
    """Check an answer. `pages` maps each opened source number to its full text."""
    check = Check()
    for line, sentence in split_sentences(text):
        if UNCONFIRMED.match(sentence):
            rest = CITE.sub("", UNCONFIRMED.sub("", sentence)).strip()
            if rest:
                check.unconfirmed.append(rest)
            continue
        cites = _cites(sentence)
        check.sentences.append(Sentence(sentence, cites, _problem(sentence, cites, pages), line))
    return check


def _cites(text: str) -> list[int]:
    return list(dict.fromkeys(int(n) for n in CITE.findall(text)))


def _problem(sentence: str, cites: list[int], pages: dict[int, str]) -> str:
    if not cites:
        # A short lead-in such as "To water basil:" states nothing by itself.
        lead_in = sentence.endswith(":") and len(sentence.split()) <= 12
        return "" if lead_in else "no source given"
    unknown = [n for n in cites if n not in pages]
    if unknown:
        return f"source {_list(unknown)} was not opened in this run"
    bare = CITE.sub("", sentence)
    numbers, words = _numbers(bare, words=False), _main_words(bare)
    best = {n: _best_passage(pages[n], numbers, words, PASSAGE)[1:] for n in cites}
    missing = sorted(numbers - set().union(*(b[0] for b in best.values())))
    if missing:
        return f"the number {', '.join(missing)} is not in source {_list(cites)}"
    if words:
        if len(set().union(*(b[1] for b in best.values()))) / len(words) < WORD_MATCH:
            return f"no passage in source {_list(cites)} matches this wording"
        weak = [n for n in cites if len(best[n][1]) / len(words) < WORD_MATCH_EACH]
        if weak:
            return f"no passage in source {_list(weak)} matches this wording"
    return ""


def _best_passage(page: str, numbers: set[str], words: set[str], size: int):
    """The best-matching stretch of a page, with the numbers and words found in it."""
    best = (page[:size], set(), set())
    for start in range(0, max(len(page) - size + STEP, 1), STEP):
        text = page[start : start + size]
        found = (text, numbers & _numbers(text), words & _main_words(text))
        if (len(found[1]), len(found[2])) > (len(best[1]), len(best[2])):
            best = found
    return best


def closest(page: str, sentence: str, size: int = 900) -> tuple[str, str, float]:
    """The passage and the single line of a page nearest to a sentence, and how near it is."""
    bare = CITE.sub("", sentence)
    numbers, words = _numbers(bare, words=False), _main_words(bare)
    passage, _, found = _best_passage(page, numbers, words, size)
    lines = [part for _, part in split_sentences(passage)] or [passage]
    line = max(lines, key=lambda part: len(words & _main_words(part)))
    return passage, line, len(found) / max(len(words), 1)


def _list(numbers) -> str:
    return "".join(f"[{n}]" for n in numbers)


def _main_words(text: str) -> set[str]:
    """Longer words cut to five letters, so 'watering' matches 'waters'."""
    words = re.findall(r"[^\W\d_]{4,}", text.lower())
    return {w[:5] for w in words if w not in COMMON}


def _numbers(text: str, words: bool = True) -> set[str]:
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text.lower())
    numbers = {n.rstrip("0").rstrip(".") if "." in n else n for n in re.findall(r"\d+(?:\.\d+)?", text)}
    if words:  # a page may say "six" where the answer says "6"
        numbers |= {NUMBER_WORDS[w] for w in re.findall(r"[a-z]+", text) if w in NUMBER_WORDS}
    return numbers


# ---------- tidying and splitting ----------

SHORT_FORMS = re.compile(r"\b(e\.g|i\.e|approx|vs|dr|mr|mrs|ms|u\.s|u\.k)\.", re.IGNORECASE)


def tidy(text: str) -> str:
    """Give citations one form, and drop formatting and any source list it wrote."""
    text = re.split(r"\n\s*\**(?:sources|references)\**\s*:?\**\s*\n", text, flags=re.IGNORECASE)[0]
    text = re.sub(r"!?\[([^\]\d][^\]]*)\]\(\S*\)", r"\1", text)  # links and images: keep the words
    text = re.sub(r"\[(\d+)\]\(\S*\)", r"[\1]", text)
    text = re.sub(r"[\[(]\s*sources?\s*\[?(\d+)\]?\s*[\])]", r"[\1]", text, flags=re.IGNORECASE)
    text = re.sub(
        r"\[\s*(\d+(?:\s*(?:,|and|&)\s*\d+)+)\s*\]",
        lambda m: "".join(f"[{n}]" for n in re.findall(r"\d+", m.group(1))),
        text,
    )
    text = re.sub(r"[*`#]+", "", text)
    # Move "sentence. [1]" to "sentence [1]."
    return re.sub(r"([.!?])[ \t]*((?:\[\d+\][ \t]*)+)", lambda m: f" {m[2].strip()}{m[1]} ", text)


def split_sentences(text: str) -> list[tuple[int, str]]:
    """Return (line number, sentence) pairs."""
    sentences = []
    for number, line in enumerate(tidy(text).splitlines()):
        line = re.sub(r"^\s*(?:[-•–+]|\d{1,2}[.)])\s+", "", line).strip()
        line = SHORT_FORMS.sub(lambda m: m.group().replace(".", "\0"), line)
        for part in re.split(r"(?<=[.!?])\s+(?=[\"'“‘(]?[A-Z0-9])", line):
            part = re.sub(r"\s+", " ", part.replace("\0", ".")).strip()
            if re.search(r"\w", CITE.sub("", part)):
                sentences.append((number, part))
    return sentences
