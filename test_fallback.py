"""
test_fallback.py
================
Demonstrates the fallback mechanism with a deliberate failure - the "tested
with at least one failure scenario" the assignment requires.

The PRIMARY model is set to a fake model name with a bad key (guaranteed to
fail); the FALLBACK is a working model. The handler should fail on the primary,
then recover on the fallback.

Run:
    python test_fallback.py

Look for:
  * "[fallback] PRIMARY attempt 1 failed: ..."
  * "[fallback] PRIMARY attempt 2 failed: ..."
  * a final result tagged "FALLBACK LLM" with a real answer.
"""

import path_setup  # noqa: F401, E402

from crewai import LLM

from crew import build_crew
from fallback.fallback_handler import run_with_fallback
from monitoring.langfuse_config import setup_langfuse

setup_langfuse()

broken_primary = LLM(model="openai/this-model-does-not-exist", api_key="sk-broken")
working_fallback = LLM(model="groq/llama-3.3-70b-versatile", temperature=0.3)

print("\n>>> Forcing the primary model to fail, expecting fallback recovery...\n")

result = run_with_fallback(
    build_crew_fn=build_crew,
    inputs={
        "raw_query": "near Clifton Karachi with my HBL credit and Standard Chartered cards",
        "cards": "HBL Credit Card, Standard Chartered Credit Card",
        "location": "Clifton, Karachi",
    },
    primary_llm=broken_primary,
    fallback_llm=working_fallback,
    max_retries=2,
)

print("\n" + "=" * 60)
print("RESULT")
print("=" * 60)
print(result)
print("\nFallback used?", result.used_fallback)
print("Total attempts:", result.attempts)
