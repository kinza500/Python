"""
tools/golootlo_finder_tool.py
=============================
CUSTOM TOOL (built by me).

Checks golootlo (golootlo.pk) for a CURRENTLY-VALID discount/deal at a specific
restaurant. golootlo is a Pakistani discounts platform; we use:
  1. a cached, dated sample (data/golootlo_offers.json) - fast / offline, and
  2. a live web search scoped to golootlo when not cached.

Only deals valid on the current date are returned.

Exposes get_golootlo_discount() (structured) and GolootloFinderTool (CrewAI tool).
"""

import json
import re
from datetime import date
from typing import Type

from pydantic import BaseModel, Field

from monitoring.langfuse_config import TracedBaseTool, langfuse_tool_observe
from config import DATA_DIR
from tools.web_search_tool import search_web, url_on_site
from utils import is_valid_today, parse_discount_pct


def _load_deals():
    try:
        with open(DATA_DIR / "golootlo_offers.json", "r", encoding="utf-8") as f:
            return json.load(f).get("deals", [])
    except Exception as exc:  # noqa: BLE001
        print(f"[golootlo] Could not read deals: {exc}")
        return []


def _first_url(text):
    m = re.search(r"https?://[^\s)]+", text or "")
    return m.group(0) if m else None


_GOLOOTLO_CACHE = {}
GOLOOTLO_SITE = "golootlo.pk"


@langfuse_tool_observe(name="golootlo_discount_lookup")
def get_golootlo_discount(restaurant: str, city: str = "", allow_web: bool = True, today=None) -> dict:
    """Return {pct, deal, valid, source, source_type} for a restaurant on golootlo."""
    today = today or date.today()
    name = (restaurant or "").lower()

    # 1. cached, date-valid golootlo deal
    best = None
    for d in _load_deals():
        if d["restaurant"].lower() in name and is_valid_today(d.get("valid_from"), d.get("valid_to"), today):
            if best is None or d["pct"] > best["pct"]:
                best = {"pct": d["pct"], "deal": d.get("deal", f"{d['pct']}% off"),
                        "valid": f"{d.get('valid_from', '')} to {d.get('valid_to', '')}".strip(" to"),
                        "source": d.get("source", "https://golootlo.pk/"), "source_type": "golootlo (cached)"}
    if best:
        return best

    # 2. live web search scoped to golootlo
    if allow_web:
        key = (name, city.lower())
        if key in _GOLOOTLO_CACHE:
            return _GOLOOTLO_CACHE[key]
        text = search_web(
            f"{restaurant} {city} discount deal",
            site=GOLOOTLO_SITE,
        )
        pct = parse_discount_pct(text) or 0
        first = (restaurant.split() or [""])[0].lower()
        if pct and first and first not in text.lower():
            pct = 0
        source_url = _first_url(text)
        if pct and source_url and not url_on_site(source_url, GOLOOTLO_SITE):
            pct = 0
            source_url = None
        res = {"pct": pct, "deal": (f"{pct}% off via golootlo" if pct else "no current golootlo deal"),
               "valid": "per golootlo" if pct else None,
               "source": source_url or "https://golootlo.pk/",
               "source_type": "golootlo (web)" if pct else "none"}
        _GOLOOTLO_CACHE[key] = res
        return res

    return {"pct": 0, "deal": "no current golootlo deal", "valid": None,
            "source": "https://golootlo.pk/", "source_type": "none"}


class GolootloInput(BaseModel):
    restaurant: str = Field(..., description="Restaurant name.")
    city: str = Field("", description="City, e.g. 'Karachi'.")


class GolootloFinderTool(TracedBaseTool):
    name: str = "golootlo_discount_lookup"
    description: str = (
        "Check golootlo for a currently-valid discount/deal at a specific "
        "restaurant. Input the restaurant name (and city). Returns the discount %, "
        "the deal text, validity, and source."
    )
    args_schema: Type[BaseModel] = GolootloInput

    def _run(self, restaurant: str, city: str = "") -> str:
        d = get_golootlo_discount(restaurant, city)
        if not d["pct"]:
            return f"No currently-valid golootlo deal found for {restaurant}."
        return f"golootlo: {d['deal']} at {restaurant} (valid {d.get('valid')}). Source: {d['source']}"
