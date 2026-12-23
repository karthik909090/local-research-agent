# Local Research Agent

Ask a question in the terminal. A language model running on your own computer searches the web, reads pages, and writes a short answer with numbered sources. Before you see the answer, ordinary code checks every citation.

It uses Llama 3.1 through [Ollama](https://ollama.com). There are no API keys and nothing to pay for.

![Terminal view of a real run about keeping a basil plant alive](docs/basil-run.svg)

This is a real run. The first answer failed the check in round 11, so the model had to write it again.

## How it works

The model gets up to 15 rounds. In each round it uses one tool or tries to answer.

| Tool | What it does |
|---|---|
| `web_search` | Searches DuckDuckGo, or Yahoo if DuckDuckGo refuses |
| `search_wikipedia` | Searches Wikipedia |
| `search_reddit` | Searches Reddit, or does a web search of Reddit if Reddit refuses |
| `read_full_page` | Opens a search result and takes out the text on your computer |

1. **It has to do the work first.** It needs 4 successful, different tool calls and at least one full page read. If it answers too early, it sees "Not yet" and carries on. Failed and repeated calls do not count.
2. **Repeats are refused.** If it repeats a search, it is told to look elsewhere, or to write its answer if it has read enough.
3. **Citations are checked by code.** Every sentence must cite a page opened in this run. The sentence's numbers, and at least 60% of its main words, must appear together in one passage of the cited pages.
4. **Bad drafts go back.** After three failed drafts, or when the rounds run out, it shows only the sentences that passed and lists what it could not confirm.
5. **It looks for disagreement.** If a round is left, the model compares each sentence with the closest passage in each opened page. It then reports possible conflicts.

## Install

You need Python 3.11 or newer and [Ollama](https://ollama.com). The model is a download of about 5 GB.

```
ollama pull llama3.1:8b
```

Download this repository, open a terminal in its folder, and make a virtual environment.

Windows:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e .
```

Mac or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

I have only run it on Windows.

## Use

```
research "How do I keep a basil plant alive?"
research -f "What about in winter?"
```

`-f` asks more about your last question.

| Option | Meaning |
|---|---|
| `-m`, `--model` | Another Ollama model you have installed |
| `-o`, `--output` | Where to save reports (default `research-runs`) |
| `-r`, `--rounds` | Most rounds to use, 6 to 15 |
| `-q`, `--quiet` | Show only the answer and its sources |
| `--no-cache` | Do not reuse pages from the last 24 hours |
| `--allow-reader` | If a page cannot be read locally, send its address to r.jina.ai (off by default) |
| `--save-svg FILE` | Save the terminal view as a picture |

Each run saves a Markdown report, a web page you can open offline, and a JSON log of every step.

## Real results

I asked 8 everyday questions, once each, with the current code. Each cited sentence was then compared with its page. Claude, an AI model, did that comparison, not a person.

| Question | Result | Rounds | Pages read | Sentences the page supports |
|---|---|---|---|---|
| How do I get red wine out of a carpet? | Partly confirmed | 15 | 2 | 2 of 3 |
| Why do onions make you cry? | Partly confirmed | 15 | 3 | 6 of 6 |
| How often should I change my car's engine oil? | Partly confirmed | 15 | 2 | 1 of 1 |
| What is the difference between a virus and a bacterium? | Answered | 12 | 2 | 5 of 5 |
| How do I unclog a kitchen sink without chemicals? | Answered | 8 | 3 | 9 of 9 |
| When was the Eiffel Tower built, and how tall is it? | Partly confirmed | 15 | 3 | 2 of 2 |
| How long does an opened jar of mayonnaise last in the fridge? | Answered | 15 | 2 | 5 of 5 |
| Is it safe to reheat chicken more than once? | Answered | 11 | 2 | 5 of 5 |

- **Only 4 of 8 were fully answered.** In the other four, the model kept writing sentences without a source, so they were set aside.
- **What was left did not always answer the question.** The Eiffel Tower answer gave neither the date nor the height. Both were listed as not confirmed.
- **Every citation shown passed the code check, but one was still wrong.** The page cited for "a professional carpet cleaning service may be needed" does not say that.
- **The one disagreement it reported was false.** The two pages about chicken did not conflict.

Two earlier sets of 8 questions led to changes in the code. [All 24 results are here](docs/results.md).

## Limits

- The citation check matches words and numbers. It cannot prove that a page supports a sentence.
- A supported sentence can still be wrong, because the page can be wrong.
- It misses many real disagreements and sometimes reports false ones.
- The model is small. It can waste rounds, choose poor sources or stop without an answer.
- Many sites refuse automated visitors. It does not try to get around that.
- It does not read PDFs or pages that need JavaScript to show their text.
- Answers can follow a page's wording closely. Rewrite before you publish.
- Do not rely on it for medical, legal or safety decisions.

## What leaves your computer

**Leaves:** the search words, which go to DuckDuckGo, Yahoo, Wikipedia or Reddit, and visits to the pages it opens. Those sites can see your internet address, as with any visit. With `--allow-reader`, some page addresses also go to r.jina.ai.

**Stays:** the model, your saved reports and the page cache. If your folder is synced by a service such as OneDrive, the reports and cache are synced too.

Web text is given to the model as information, not instructions. The agent can only open search results or addresses in your question, and it blocks local and private network addresses. This lowers the risk from a hostile page but does not remove it.

## Tests

```
pip install -e ".[dev]"
pytest
```

The tests use a fake model and fake web pages, so they need neither the internet nor Ollama. A GitHub Actions workflow runs them on Windows and Linux.

## History

The first commit is my original single-file version from February 2026, with a few personal lines removed.

## Licence

[MIT](LICENSE)
