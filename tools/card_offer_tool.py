"""
tools/card_offer_tool.py
========================
CUSTOM TOOL (built by me).

Matches the EXACT card a user holds and resolves the discount that card's
OFFICIAL programme gives at a SPECIFIC restaurant, VALID ON THE CURRENT DATE.

Resolution for a card + restaurant:
  1. Cached `partner_offers` for that card whose restaurant matches AND whose
     validity window covers today  -> use that %.
  2. Else, if allowed, search the web (the card's official offers) for that exact
     card + restaurant and parse a %, trusting it only if the restaurant is named.
  3. Else 0% (no current discount).

Exposes:
  * get_offers_for_card()            -> card profile (matched card + partner_offers)
  * card_discount_for_restaurant()   -> {pct, valid, source, source_type} for a restaurant
  * CardOfferTool                    -> CrewAI tool
"""

import json
import re
from datetime import date
from typing import Type
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from monitoring.langfuse_config import TracedBaseTool, langfuse_tool_observe
from config import DATA_DIR
from tools.web_search_tool import normalize_site, search_web, url_on_site
from utils import is_valid_today, parse_discount_pct

BANK_KEYWORDS = {
    "hbl": ["hbl", "habib bank"], "ubl": ["ubl", "united bank"], "mcb": ["mcb"],
    "meezan": ["meezan"], "scb": ["standard chartered", "scb", "sc bank"],
    "alfalah": ["alfalah"], "faysal": ["faysal", "noor"], "allied": ["allied", "abl"],"bahl": ["bankalhabib", "bahl"],
}

BANK_OFFICIAL_SITES = {
    "hbl": "hbl.com",
    "ubl": "ubldigital.com",
    "mcb": "mcb.com.pk",
    "meezan": "meezanbank.com",
    "scb": "sc.com",
    "alfalah": "bankalfalah.com",
    "faysal": "faysalbank.com",
    "allied": "abl.com",
    "bahl": "bankalhabib.com",
}


def _detect_bank(card_text: str):
    t = (card_text or "").lower()
    for bank, kws in BANK_KEYWORDS.items():
        if any(k in t for k in kws):
            return bank
    return None


def _load_db() -> dict:
    try:
        with open(DATA_DIR / "card_offers.json", "r", encoding="utf-8") as f:
            return json.load(f).get("offers", {})
    except Exception as exc:  # noqa: BLE001
        print(f"[card_offer_tool] Could not read offer DB: {exc}")
        return {}


def _match_card(cards: list, card_text: str):
    t = (card_text or "").lower()
    want_debit = any(w in t for w in ["debit", "prepaid", "wiz"])
    want_credit = "credit" in t
    best, score_best = None, -1
    for c in cards:
        s = 0
        if c["name"].lower() in t:
            s += 3
        for a in c.get("aliases", []):
            if a in t:
                s += 1
        if want_debit and c["type"] in ("debit", "prepaid"):
            s += 2
        if want_credit and c["type"] == "credit":
            s += 2
        if s > score_best:
            best, score_best = c, s
    if score_best <= 0:
        for c in cards:
            if want_debit and c["type"] in ("debit", "prepaid"):
                return c, False
            if want_credit and c["type"] == "credit":
                return c, False
        return cards[0], False
    return best, (score_best >= 3)


def _first_url(text):
    m = re.search(r"https?://[^\s)]+", text or "")
    return m.group(0) if m else None


def _official_site(card_data: dict) -> str | None:
    """Official bank domain for web lookups (from card source URL or bank key)."""
    source = card_data.get("source")
    if source:
        domain = normalize_site(urlparse(source).netloc or source)
        if domain:
            return domain
    bank = card_data.get("bank")
    return BANK_OFFICIAL_SITES.get(bank) if bank else None


@langfuse_tool_observe(name="card_dining_offer_lookup")
def get_offers_for_card(card_name: str) -> dict:
    """Return the card profile: matched card + its dated partner_offers."""
    bank = _detect_bank(card_name)
    if bank is None:
        return {"card": card_name, "bank": None, "matched_card": card_name, "exact_match": False,
                "found": True, "partner_offers": [], "source": None, "bank_display": "Unknown"}
    db = _load_db()
    bank_data = db.get(bank, {})
    cards = bank_data.get("cards", [])
    if not cards:
        return {"card": card_name, "bank": bank, "matched_card": card_name, "exact_match": False,
                "found": True, "partner_offers": [], "source": None,
                "bank_display": bank_data.get("display", bank.upper())}
    matched, exact = _match_card(cards, card_name)
    return {
        "card": card_name, "bank": bank, "bank_display": bank_data.get("display", bank.upper()),
        "matched_card": matched["name"], "card_type": matched.get("type"),
        "exact_match": exact, "found": True,
        "partner_offers": matched.get("partner_offers", []),
        "source": matched.get("source"),
    }


_CARD_DISC_CACHE = {}


@langfuse_tool_observe(name="card_discount_for_restaurant")
def card_discount_for_restaurant(card_data: dict, restaurant: str, city: str = "",
                                 allow_web: bool = True, today=None) -> dict:
    """Discount this card gives at this restaurant, valid today."""
    today = today or date.today()
    name = (restaurant or "").lower()

    # 1. cached, date-valid partner offer
    best = None
    for off in card_data.get("partner_offers", []):
        if off["restaurant"].lower() in name and is_valid_today(off.get("valid_from"), off.get("valid_to"), today):
            if best is None or off["pct"] > best["pct"]:
                best = {"pct": off["pct"],
                        "valid": f"{off.get('valid_from', '')} to {off.get('valid_to', '')}".strip(" to"),
                        "source": off.get("source") or card_data.get("source"),
                        "source_type": "official (cached)"}
    if best:
        return best

    # 2. live web lookup on the bank's official website only
    matched = card_data.get("matched_card")
    official_site = _official_site(card_data)
    if allow_web and matched and official_site:
        key = (matched, name, official_site)
        if key in _CARD_DISC_CACHE:
            return _CARD_DISC_CACHE[key]
        text = search_web(
            f"{matched} {restaurant} {city} dining discount offer",
            site=official_site,
        )
        pct = parse_discount_pct(text) or 0
        first = (restaurant.split() or [""])[0].lower()
        if pct and first and first not in text.lower():
            pct = 0
        source_url = _first_url(text)
        if pct and source_url and not url_on_site(source_url, official_site):
            pct = 0
            source_url = None
        res = {
            "pct": pct,
            "valid": "per official bank website" if pct else None,
            "source": source_url or card_data.get("source"),
            "source_type": "official (web)" if pct else "none",
        }
        _CARD_DISC_CACHE[key] = res
        return res

    return {"pct": 0, "valid": None, "source": card_data.get("source"), "source_type": "none"}


class CardOfferInput(BaseModel):
    card_name: str = Field(..., description="The exact card, e.g. 'HBL Credit Card'.")


class CardOfferTool(TracedBaseTool):
    name: str = "card_dining_offer_lookup"
    description: str = (
        "Look up a specific card's official dining partner offers (per restaurant, "
        "with validity dates). Input the exact card name. Returns the matched card "
        "and its currently-valid partner discounts with source links."
    )
    args_schema: Type[BaseModel] = CardOfferInput

    def _run(self, card_name: str) -> str:
        d = get_offers_for_card(card_name)
        today = date.today()
        valid = [o for o in d.get("partner_offers", [])
                 if is_valid_today(o.get("valid_from"), o.get("valid_to"), today)]
        if not valid:
            return (f"No currently-valid cached partner offers for "
                    f"{d.get('matched_card') or card_name}. Use web search per restaurant.")
        lines = [f"Valid partner offers for {d.get('matched_card')} (as of {today}):"]
        for o in valid:
            lines.append(f"- {o['restaurant']}: {o['pct']}% (valid {o.get('valid_from')}..{o.get('valid_to')})")
        lines.append(f"Source: {d.get('source')}")
        return "\n".join(lines)
