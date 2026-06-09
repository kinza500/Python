"""
utils.py
========
Small, dependency-free helpers shared by the tools and the pipeline.

Kept separate so both the deterministic pipeline (used by the GUI) and the
CrewAI tools use exactly the same logic - no drift between the two.
"""

import math
import re
from datetime import date, datetime


def _parse_date(s):
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def is_valid_today(valid_from=None, valid_to=None, today=None) -> bool:
    """True if an offer is active on `today` (defaults to the real current date).
    Unparseable/missing dates are treated as 'no bound' (valid)."""
    today = today or date.today()
    vf, vt = _parse_date(valid_from), _parse_date(valid_to)
    if vf and today < vf:
        return False
    if vt and today > vt:
        return False
    return True

# Rough average spend PER PERSON (PKR) by cuisine keyword. Used to estimate a
# bill so we can rank restaurants by *how much you'd actually save*. These are
# deliberate ball-park figures for a student project - tune them as you like.
CUISINE_PER_PERSON_PKR = {
    "bbq": 1500, "pakistani": 1500, "karahi": 1500, "biryani": 1200, "mughlai": 1600,
    "cafe": 1200, "bakery": 1000, "dessert": 900,
    "chinese": 1800, "thai": 1800,
    "continental": 3000, "mediterranean": 3000, "italian": 3000, "european": 3000,
    "french": 3500, "japanese": 3500, "seafood": 3500, "steak": 3500,
    "american": 1800, "tex-mex": 1800, "burger": 1500, "afghani": 1600,
}
DEFAULT_PER_PERSON_PKR = 1800

# The three ordering channels we compare for every card (assignment request):
#   1. paying directly with the card (dine-in / counter)
#   2. ordering online from the restaurant's own website with the card
#   3. ordering from foodpanda with the card
CHANNELS = [
    ("dine_in", "Dine-in / card"),
    ("restaurant_website", "Restaurant website"),
    ("foodpanda", "foodpanda"),
]


def estimate_bill_pkr(cuisine: str, party_size: int) -> int:
    """Estimate a total bill in PKR from the cuisine and number of people."""
    cuisine = (cuisine or "").lower()
    per_person = DEFAULT_PER_PERSON_PKR
    for keyword, price in CUISINE_PER_PERSON_PKR.items():
        if keyword in cuisine:
            per_person = price
            break
    return per_person * max(1, int(party_size or 1))


def parse_discount_pct(text: str):
    """Return the first percentage found in a string (e.g. '15% off' -> 15)."""
    if not text:
        return None
    m = re.search(r"(\d{1,2})\s*%", text)
    return int(m.group(1)) if m else None


def parse_pkr_cap(text: str):
    """
    Return a numeric PKR cap if the offer text mentions one
    (e.g. 'Up to 1500 per month' -> 1500). Returns None if not found.
    """
    if not text:
        return None
    # Look for a standalone number of 3+ digits (a rupee cap), ignoring percents.
    cleaned = re.sub(r"\d{1,2}\s*%", "", text)
    m = re.search(r"\b(\d{3,6})\b", cleaned)
    return int(m.group(1)) if m else None


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km between two points. None if any coord missing."""
    try:
        if None in (lat1, lon1, lat2, lon2):
            return None
        if 0 in (lat1, lon1) or 0 in (lat2, lon2):
            return None  # our offline 'default' rows use 0,0 as "unknown"
        r = 6371.0
        p1, p2 = math.radians(lat1), math.radians(lat2)
        dphi = math.radians(lat2 - lat1)
        dlmb = math.radians(lon2 - lon1)
        a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
        return round(2 * r * math.asin(math.sqrt(a)), 1)
    except Exception:  # noqa: BLE001
        return None
