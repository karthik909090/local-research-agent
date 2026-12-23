"""Every limit in one place, so the rules are easy to find and change."""

DEFAULT_MODEL = "llama3.1:8b"
OLLAMA_URL = "http://127.0.0.1:11434"  # always this computer
CONTEXT_TOKENS = 10240
ANSWER_TOKENS = 900
MODEL_TIMEOUT = 300  # seconds

# The rules of the loop
MIN_TOOL_CALLS = 4  # successful, different calls needed before answering
MIN_PAGES = 1  # full pages that must have been read before answering
MAX_ROUNDS = 15
MIN_ROUNDS = 6  # lowest value --rounds accepts: 4 calls, an answer, one rewrite
MAX_DRAFTS = 3  # answers it may try before unconfirmed sentences are set aside

# Web limits
USER_AGENT = "ResearchAgent/2.0 (local research tool; python-requests)"
CONNECT_TIMEOUT = 8
READ_TIMEOUT = 12
TOTAL_TIMEOUT = 30  # for one page, including redirects
MAX_BYTES = 3_000_000
MAX_REDIRECTS = 5
RETRIES = 2
MIN_PAGE_CHARS = 200  # less than this means the page could not really be read
MAX_PAGE_CHARS = 40_000

# Cache
CACHE_HOURS = 24
CACHE_FILES = 200

# How much text the model is shown at once
SOURCE_CHARS_TOTAL = 18_000
SOURCE_CHARS_EACH = 7_000
MAX_LEADS_SHOWN = 12
