import ollama
import requests
from duckduckgo_search import DDGS
from rich.console import Console
import json
import re
import time

console = Console()

# ─────────────────────────────────────────
# TOOLS
# ─────────────────────────────────────────

def web_search(query: str, max_results: int = 7) -> str:
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
        if not results:
            return "No results found."
        output = ""
        for r in results:
            output += f"Title: {r['title']}\nURL: {r['href']}\nSnippet: {r['body']}\n\n"
        return output
    except Exception as e:
        return f"Search error: {e}"


def read_full_page(url: str) -> str:
    try:
        response = requests.get(
            f"https://r.jina.ai/{url}",
            headers={"Accept": "text/plain"},
            timeout=15
        )
        return response.text[:5000]
    except Exception as e:
        return f"Page read error: {e}"


def search_reddit(query: str) -> str:
    try:
        response = requests.get(
            f"https://www.reddit.com/search.json?q={query}&sort=relevance&limit=5",
            headers={"User-Agent": "ResearchAgent/1.0"},
            timeout=10
        )
        posts = response.json()["data"]["children"]
        output = ""
        for p in posts:
            d = p["data"]
            output += f"Title: {d['title']}\nSubreddit: r/{d['subreddit']}\nURL: https://reddit.com{d['permalink']}\n\n"
        return output or "No Reddit results."
    except Exception as e:
        return f"Reddit error: {e}"


def search_wikipedia(query: str) -> str:
    try:
        search_resp = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params={"action": "query", "list": "search", "srsearch": query, "format": "json", "srlimit": 1},
            timeout=10
        )
        results = search_resp.json().get("query", {}).get("search", [])
        if not results:
            return "No Wikipedia article found."
        page_title = results[0]["title"]
        summary_resp = requests.get(
            f"https://en.wikipedia.org/api/rest_v1/page/summary/{requests.utils.quote(page_title)}",
            timeout=10
        )
        data = summary_resp.json()
        return f"Wikipedia - {page_title}:\n{data.get('extract', 'No summary available.')}"
    except Exception as e:
        return f"Wikipedia error: {e}"


# ─────────────────────────────────────────
# SYSTEM PROMPT — strict, anti-hallucination
# ─────────────────────────────────────────

SYSTEM_PROMPT = """You are a research agent. Your ONLY job is to search the web and report REAL results.

CRITICAL RULES:
- NEVER make up information, dates or names
- NEVER answer from memory or training data
- You MUST search the web first and base your answer ONLY on real search results
- Call ONE tool per response, then WAIT for results
- Do NOT call multiple tools in one response
- Do NOT include "site:" in search queries — it does not work
- Only write FINAL_ANSWER after you have received REAL search results

AVAILABLE TOOLS:
1. web_search(query)       - Search the web
2. read_full_page(url)     - Read a full webpage
3. search_reddit(query)    - Search Reddit
4. search_wikipedia(query) - Search Wikipedia

TOOL CALL FORMAT — use EXACTLY this, one tool per message:
TOOL: tool_name
ARGS: {"key": "value"}

When done, use exactly:
FINAL_ANSWER: [answer based only on real search results above]
"""

# ─────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────

def extract_final_answer(text: str):
    patterns = [
        r"FINAL_ANSWER:\s*(.+)",
        r"\*\*FINAL_ANSWER\*\*\s*(.+)",
        r"FINAL_ANSWER\s+(.+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.DOTALL | re.IGNORECASE)
        if match:
            return match.group(1).strip()
    return None


def extract_tool_call(text: str):
    """Extract the FIRST tool call only — ignore any extras"""
    tool_match = re.search(r"TOOL:\s*(\w+)", text)
    args_match = re.search(r"ARGS:\s*(\{.*?\})", text, re.DOTALL)
    if tool_match and args_match:
        try:
            tool_name = tool_match.group(1).strip()
            args = json.loads(args_match.group(1))
            return tool_name, args
        except json.JSONDecodeError:
            return None, None
    return None, None


TOOLS = {
    "web_search": web_search,
    "read_full_page": read_full_page,
    "search_reddit": search_reddit,
    "search_wikipedia": search_wikipedia,
}

# ─────────────────────────────────────────
# AGENT
# ─────────────────────────────────────────

def run_agent(user_query: str, model: str = "llama3.1:8b", max_iterations: int = 15):
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Research this thoroughly using REAL web searches only: {user_query}\n\n"
                "Start with your FIRST web_search NOW. Do NOT answer yet. ONE tool call only."
            )
        }
    ]

    console.print(f"\n[bold cyan]🔍 Researching:[/bold cyan] {user_query}")
    console.print("=" * 60)

    searched_queries = []
    real_results_count = 0

    for i in range(max_iterations):
        console.print(f"\n[yellow]📌 Iteration {i+1}/{max_iterations}[/yellow]")

        try:
            response = ollama.chat(
                model=model,
                messages=messages,
                options={
                    "temperature": 0.1,
                    "num_ctx": 8192,
                    "num_predict": 512,
                }
            )
        except Exception as e:
            console.print(f"[red]Ollama error: {e}[/red]")
            break

        reply = response["message"]["content"]
        messages.append({"role": "assistant", "content": reply})
        console.print(f"[dim]{reply[:300]}[/dim]")

        # ── Check Final Answer ──
        final = extract_final_answer(reply)
        if final:
            if real_results_count < 4:
                console.print(f"[orange]⚠ Only {real_results_count} real searches done. Forcing more...[/orange]")
                messages.append({
                    "role": "user",
                    "content": f"You have only done {real_results_count} real searches. Do at least 4 before answering. Search more now with ONE tool call."
                })
                continue
            console.print(f"\n[bold green]✅ FINAL ANSWER:[/bold green]\n{'='*60}\n{final}")
            return final

        # ── Extract ONE Tool Call ──
        tool_name, args = extract_tool_call(reply)

        if tool_name and args:
            search_key = f"{tool_name}:{json.dumps(args)}"
            if search_key in searched_queries:
                console.print(f"[orange]⚠ Repeated search. Forcing different query...[/orange]")
                messages.append({
                    "role": "user",
                    "content": "You already ran this exact search. Use a DIFFERENT query or tool. ONE tool call only."
                })
                continue

            searched_queries.append(search_key)
            console.print(f"\n[green]🔧 Tool:[/green] {tool_name} | [green]Args:[/green] {args}")

            if tool_name in TOOLS:
                result = TOOLS[tool_name](**args)
                real_results_count += 1
            else:
                result = f"Unknown tool '{tool_name}'. Available: {list(TOOLS.keys())}"

            console.print(f"[dim]Preview: {result[:400]}[/dim]")
            console.print(f"[cyan]✓ Real searches done: {real_results_count}[/cyan]")

            messages.append({
                "role": "user",
                "content": (
                    f"Real search result for {tool_name}({args}):\n{result}\n\n"
                    f"Searches completed: {real_results_count}. "
                    f"{'Search more — use ONE tool call with a different query.' if real_results_count < 4 else 'You may now give FINAL_ANSWER or keep searching.'}"
                )
            })
            time.sleep(0.5)

        else:
            messages.append({
                "role": "user",
                "content": (
                    "You must call exactly ONE tool now. Use this format:\n"
                    "TOOL: web_search\n"
                    'ARGS: {"query": "your search here"}\n\n'
                    "Do NOT use site: operator. Do NOT call multiple tools."
                )
            })

    console.print("[red]Max iterations reached.[/red]")
    return "Research incomplete."


# ─────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────

if __name__ == "__main__":
    console.print("\n[bold]🤖 Local Deep Search Agent[/bold]")
    console.print("[dim]Anti-hallucination | Forces real searches | Ollama + DuckDuckGo[/dim]\n")

    console.print("Select model:")
    console.print("  [cyan]1[/cyan]. llama3.2:3b  (fastest)")
    console.print("  [cyan]2[/cyan]. llama3.1:8b  (balanced) ← recommended")
    console.print("  [cyan]3[/cyan]. llama3.1:70b (deepest, needs 48GB RAM)")

    choice = input("\nChoice (1/2/3) [default 2]: ").strip() or "2"
    models = {"1": "llama3.2:3b", "2": "llama3.1:8b", "3": "llama3.1:70b"}
    model = models.get(choice, "llama3.1:8b")

    query = input("\nEnter your research query: ").strip()
    run_agent(query, model=model)