"""
intake/query_parser.py
======================
Feature 4: Natural-language intake.

Turns a free-text request like
    "halal dinner for 4 near Gulberg Lahore under Rs 6000 with my HBL and UBL cards"
into the structured request the pipeline understands.

This is a DETERMINISTIC parser (keywords + regex) so it always works with no
API key and no latency. The CrewAI Intake Agent provides the LLM-based version
inside the agentic workflow; this function powers the GUI and is used to
pre-fill the form fields.
"""

import re

BANK_HINTS = {
    "hbl": "HBL Credit Card", "habib": "HBL Credit Card",
    "ubl": "UBL Credit Card", "united bank": "UBL Credit Card",
    "mcb": "MCB Credit Card",
    "meezan": "Meezan Visa Debit Card",
    "standard chartered": "Standard Chartered Credit Card", "scb": "Standard Chartered Credit Card",
    "alfalah": "Bank Alfalah Credit Card",
    "faysal": "Faysal Bank Noor Credit Card",
    "allied": "Allied Bank Credit Card", "abl": "Allied Bank Credit Card",
}

CUISINE_HINTS = [
    "pakistani", "bbq", "karahi", "biryani", "chinese", "thai", "italian",
    "continental", "mediterranean", "japanese", "seafood", "american", "burger",
    "cafe", "afghani", "desi", "fast food",
]

# Common Pakistani areas/cities to help pull the location out of free text.
LOCATION_HINTS = [
    "clifton", "dha", "gulberg", "mm alam", "f-7", "f-6", "f-8", "blue area",
    "saddar", "bahadurabad", "tariq road", "zamzama", "liberty", "johar town",
    "karachi", "lahore", "islamabad", "rawalpindi", "faisalabad", "peshawar", "multan",
]


def parse_query(text: str) -> dict:
    """Parse free text into a partial request dict (only the fields it finds)."""
    out = {}
    if not text:
        return out
    t = text.lower()

    # cards
    cards = []
    for hint, card in BANK_HINTS.items():
        if hint in t and card not in cards:
            cards.append(card)
    if cards:
        out["cards"] = cards

    # party size: "for 4", "4 people", "party of 4"
    m = re.search(r"(?:for|party of)\s+(\d{1,2})", t) or re.search(r"(\d{1,2})\s+(?:people|persons|pax)", t)
    if m:
        out["party_size"] = int(m.group(1))

    # budget: "under Rs 6000", "below 6000", "budget 6000"
    m = re.search(r"(?:under|below|budget|upto|up to|max)\s*(?:rs\.?|pkr)?\s*(\d{3,6})", t)
    if m:
        out["budget_pkr"] = int(m.group(1))

    # radius: "within 2 km"
    m = re.search(r"within\s*(\d{1,2})\s*km", t)
    if m:
        out["radius_km"] = int(m.group(1))

    # halal
    if "halal" in t:
        out["halal_only"] = True

    # cuisines
    cuisines = [c for c in CUISINE_HINTS if c in t]
    if cuisines:
        out["cuisines"] = cuisines

    # location: take the longest matching hint phrase present
    found_locs = [loc for loc in LOCATION_HINTS if loc in t]
    if found_locs:
        found_locs.sort(key=len, reverse=True)
        # try to grab the hint plus a following city for nicer display
        out["location"] = found_locs[0].title()

    return out
