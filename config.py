"""
config.py
=========
One place for all configuration. A beginner should only ever need to edit the
.env file (copied from .env.example) - not this file.

What this module gives the rest of the project:
  * PRIMARY_LLM   -> the main model the agents use
  * FALLBACK_LLM  -> a different model/provider used if the primary one fails
  * helper flags  -> whether keys exist, base paths, etc.

CrewAI talks to models through LiteLLM, so a model is just a string like
"openai/gpt-4o-mini" or "groq/llama-3.3-70b-versatile" plus an API key.
"""

import path_setup  # noqa: F401, E402

import os
from pathlib import Path

from dotenv import load_dotenv

# Load variables from a local .env file (if present) into the environment.
load_dotenv()

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "outputs"
OUTPUT_DIR.mkdir(exist_ok=True)

# ---------------------------------------------------------------------------
# API keys (read from environment; may be empty - the app still runs)
# ---------------------------------------------------------------------------
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")  # for Gemini, optional
SERPER_API_KEY = os.getenv("SERPER_API_KEY", "")  # optional web-search key

# ---------------------------------------------------------------------------
# Model names - change these in .env if you like
# ---------------------------------------------------------------------------
PRIMARY_MODEL = os.getenv("PRIMARY_MODEL", "openai/gpt-4o-mini")
FALLBACK_MODEL = os.getenv("FALLBACK_MODEL", "groq/llama-3.3-70b-versatile")


def build_llms():
    """
    Build the primary and fallback LLM objects for CrewAI.

    Returns
    -------
    (primary_llm, fallback_llm)
        Two crewai.LLM objects. fallback_llm may be None if no fallback key
        is configured - the fallback handler deals with that gracefully.
    """
    # Imported here (not at top) so the file can be inspected even if crewai
    # is not yet installed.
    from crewai import LLM

    primary_llm = LLM(model=PRIMARY_MODEL, temperature=0.3)

    fallback_llm = None
    # Only build a fallback if we actually have a key for a *different* provider.
    if GROQ_API_KEY and FALLBACK_MODEL.startswith("groq/"):
        fallback_llm = LLM(model=FALLBACK_MODEL, temperature=0.3)
    elif GOOGLE_API_KEY and FALLBACK_MODEL.startswith("gemini/"):
        fallback_llm = LLM(model=FALLBACK_MODEL, temperature=0.3)

    return primary_llm, fallback_llm


def keys_summary() -> dict:
    """Tiny helper so the UI can show the user what is configured."""
    return {
        "openai": bool(OPENAI_API_KEY),
        "groq": bool(GROQ_API_KEY),
        "google_gemini": bool(GOOGLE_API_KEY),
        "serper_search": bool(SERPER_API_KEY),
        "langfuse": bool(os.getenv("LANGFUSE_PUBLIC_KEY")),
    }
