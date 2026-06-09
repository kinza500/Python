"""
tools/web_search_tool.py
========================
A general web-search tool with its own fallback chain:

    1. Serper.dev (Google)  - needs SERPER_API_KEY
    2. DuckDuckGo (keyless)  - needs `ddgs`
    3. Honest empty message  - never raises

Pass `site=` to restrict results to one official domain (e.g. foodpanda.pk, hbl.com).

Exposes:
  * search_web(query, site=None) -> str
  * WebSearchTool               (CrewAI tool wrapper used by the agents)
"""

from typing import Type
from urllib.parse import urlparse

import requests
from pydantic import BaseModel, Field

from monitoring.langfuse_config import TracedBaseTool, langfuse_tool_observe
from config import SERPER_API_KEY


def normalize_site(site: str | None) -> str | None:
    """Return a bare domain like 'foodpanda.pk' from 'site:foodpanda.pk' or a URL."""
    if not site:
        return None
    site = site.strip().lower()
    if site.startswith("http://") or site.startswith("https://"):
        site = urlparse(site).netloc
    if site.startswith("site:"):
        site = site[5:].strip()
    return site.removeprefix("www.") or None


def url_on_site(url: str, site: str) -> bool:
    """True when url belongs to the given official domain."""
    domain = normalize_site(site)
    if not url or not domain:
        return False
    host = urlparse(url).netloc.lower().removeprefix("www.")
    return host == domain or host.endswith("." + domain)


def _format_results(query: str, rows: list[tuple[str, str, str]], site: str | None) -> str:
    domain = normalize_site(site)
    if domain:
        rows = [(t, s, u) for t, s, u in rows if url_on_site(u, domain)]
    if not rows:
        scope = f" on {domain}" if domain else ""
        return f"No live web results were available for '{query}'{scope}."
    label = f"Web results for '{query}'"
    if domain:
        label += f" (official site: {domain})"
    lines = [f"{label}:"]
    for title, snippet, link in rows:
        lines.append(f"- {title}: {snippet} ({link})")
    return "\n".join(lines)


@langfuse_tool_observe(name="web_search")
def search_web(query: str, num: int = 6, site: str | None = None) -> str:
    """Run a web search and return readable result lines. Never raises."""
    domain = normalize_site(site)
    full_query = f"site:{domain} {query}" if domain else query

    # --- Attempt 1: Serper.dev (Google) ---
    if SERPER_API_KEY:
        try:
            resp = requests.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": SERPER_API_KEY, "Content-Type": "application/json"},
                json={"q": full_query, "num": num}, timeout=15,
            )
            resp.raise_for_status()
            results = resp.json().get("organic", [])
            if results:
                rows = [
                    (r.get("title", ""), r.get("snippet", ""), r.get("link", ""))
                    for r in results[:num]
                ]
                return _format_results(query, rows, domain)
        except Exception as exc:  # noqa: BLE001
            print(f"[web_search] Serper failed, trying DuckDuckGo: {exc}")

    # --- Attempt 2: DuckDuckGo (keyless) ---
    try:
        from ddgs import DDGS
        with DDGS() as ddgs:
            hits = list(ddgs.text(full_query, max_results=num))
        if hits:
            rows = [
                (h.get("title", ""), h.get("body", ""), h.get("href", ""))
                for h in hits
            ]
            return _format_results(query, rows, domain)
    except Exception as exc:  # noqa: BLE001
        print(f"[web_search] DuckDuckGo failed: {exc}")

    # --- Attempt 3: graceful empty ---
    return _format_results(query, [], domain)


class WebSearchInput(BaseModel):
    query: str = Field(..., description="The search query, e.g. 'HBL Credit Card dining offers'")


class WebSearchTool(TracedBaseTool):
    name: str = "web_search"
    description: str = (
        "Search the public web for up-to-date information. For official sources, "
        "include site:domain in the query (e.g. 'site:hbl.com HBL dining offers'). "
        "Returns result titles, snippets, and links."
    )
    args_schema: Type[BaseModel] = WebSearchInput

    def _run(self, query: str) -> str:
        return search_web(query)
