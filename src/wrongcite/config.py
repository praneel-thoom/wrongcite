"""Settings. Every value can be overridden with an environment variable."""
import os
from pathlib import Path

OLLAMA_URL = os.getenv("WRONGCITE_OLLAMA_URL", "http://127.0.0.1:11434")
MODEL = os.getenv("WRONGCITE_MODEL", "qwen3.5:4b")
MODEL_THREADS = int(os.getenv("WRONGCITE_MODEL_THREADS", "0"))  # 0 lets Ollama choose

# Chosen on four papers, then tested on four others (see eval/). Changing the
# model or the prompt in judge.py means this has to be chosen again.
THRESHOLD = float(os.getenv("WRONGCITE_THRESHOLD", "0.265"))

DATA_DIR = Path(os.getenv("WRONGCITE_DATA_DIR", "data"))
CONCURRENCY = int(os.getenv("WRONGCITE_CONCURRENCY", "4"))
SOURCES = [s for s in os.getenv("WRONGCITE_SOURCES", "arxiv,crossref,openalex").split(",") if s]

# Limits that keep a public site affordable.
MAX_MB = int(os.getenv("WRONGCITE_MAX_MB", "15"))
MAX_PAGES = int(os.getenv("WRONGCITE_MAX_PAGES", "60"))
MAX_CITATIONS = int(os.getenv("WRONGCITE_MAX_CITATIONS", "40"))
MAX_QUEUE = int(os.getenv("WRONGCITE_MAX_QUEUE", "5"))
KEEP_HOURS = float(os.getenv("WRONGCITE_KEEP_HOURS", "24"))

# Optional. Crossref gives named callers a faster queue, and OpenAlex gives
# callers with a free key a larger daily allowance.
CONTACT_EMAIL = os.getenv("WRONGCITE_CONTACT_EMAIL", "")
OPENALEX_KEY = os.getenv("WRONGCITE_OPENALEX_KEY", "")
