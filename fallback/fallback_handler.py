"""
fallback/fallback_handler.py
============================
The assignment requires a visible, testable fallback mechanism. This module
provides it at the most important level: running the whole crew.

Strategy (layered, so a single failure never crashes the app):

    Layer 1  Run the crew with the PRIMARY LLM (e.g. OpenAI), with N retries.
    Layer 2  If the primary keeps failing, rebuild the crew on the FALLBACK
             LLM (e.g. Groq Llama) and try again.
    Layer 3  If everything fails, return a graceful, human-readable error
             instead of raising - the user still gets a sensible response.

The individual TOOLS already have their own internal fallbacks (web search ->
cache, OpenStreetMap -> local list), so this handler focuses on the LLM/crew
layer. Together they cover: LLM failure, API failure, timeout, and empty output.
"""

import time
import traceback
from typing import Callable, Optional

from monitoring.langfuse_config import langfuse_observe


class FallbackResult:
    """Small container describing what happened, useful for the UI and logs."""

    def __init__(self, output: str, used_fallback: bool, attempts: int, notes: str = ""):
        self.output = output
        self.used_fallback = used_fallback
        self.attempts = attempts
        self.notes = notes

    def __str__(self) -> str:
        tag = "FALLBACK LLM" if self.used_fallback else "PRIMARY LLM"
        return f"[{tag} | attempts={self.attempts}] {self.notes}\n\n{self.output}"


def _looks_empty(text: str) -> bool:
    """Treat blank or trivially short answers as failures worth retrying."""
    return text is None or len(str(text).strip()) < 15


@langfuse_observe(name="run_with_fallback", as_type="agent", capture_input=True, capture_output=True)
def run_with_fallback(
    build_crew_fn: Callable[[object], object],
    inputs: dict,
    primary_llm,
    fallback_llm: Optional[object] = None,
    max_retries: int = 2,
) -> FallbackResult:
    """
    Run a crew with full fallback handling.

    Parameters
    ----------
    build_crew_fn : function(llm) -> Crew
        A function that builds and returns a fresh Crew using the given LLM.
        (We rebuild per attempt so we can swap the model cleanly.)
    inputs : dict
        The inputs passed to crew.kickoff(inputs=...).
    primary_llm, fallback_llm :
        The two LLMs from config.build_llms().
    max_retries : int
        How many times to retry *each* LLM before giving up on it.
    """
    attempts = 0

    # ---- Layer 1 & 2: try primary, then fallback --------------------------
    for llm, is_fallback in [(primary_llm, False), (fallback_llm, True)]:
        if llm is None:
            continue  # no fallback configured - skip cleanly

        for attempt in range(1, max_retries + 1):
            attempts += 1
            try:
                crew = build_crew_fn(llm)
                result = crew.kickoff(inputs=inputs)
                text = getattr(result, "raw", None) or str(result)

                if _looks_empty(text):
                    raise ValueError("Model returned an empty/too-short response.")

                notes = (
                    "Recovered using the fallback model."
                    if is_fallback
                    else "Completed on the primary model."
                )
                return FallbackResult(text, is_fallback, attempts, notes)

            except Exception as exc:  # noqa: BLE001
                which = "FALLBACK" if is_fallback else "PRIMARY"
                print(f"[fallback] {which} attempt {attempt} failed: {exc}")
                traceback.print_exc()
                time.sleep(1.5 * attempt)  # gentle backoff before retrying

    # ---- Layer 3: graceful final message ---------------------------------
    return FallbackResult(
        output=(
            "Sorry - the assistant could not complete the request right now. "
            "Both the primary and fallback models were unavailable. "
            "Please check your API keys / internet connection and try again. "
            "In the meantime, you can verify offers directly on your bank's website."
        ),
        used_fallback=fallback_llm is not None,
        attempts=attempts,
        notes="All model attempts failed - returning graceful message.",
    )
