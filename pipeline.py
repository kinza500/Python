"""
pipeline.py
===========
Deterministic engine powering the GUI.

Inputs: cards + location only (radius/web toggle are search settings).
Flow:
  1. Resolve each card's official offer profile.
  2. Fetch ACTIVE restaurants near the location from foodpanda (else cache).
  3. For each card x restaurant, gather currently-valid discounts from:
       - the card's official programme (cache -> web)
       - foodpanda (the restaurant's foodpanda promo)
       - golootlo (cache -> web)
  4. Return one comparison table per card.

Returns {results_by_card: [...], meta: {...}}; never raises.
"""

import path_setup  # noqa: F401, E402

from monitoring.langfuse_config import flush_langfuse, langfuse_observe
from tools.card_offer_tool import get_offers_for_card
from tools.foodpanda_finder_tool import find_foodpanda_restaurants
from tools.deal_optimizer_tool import build_comparison


def _city_from(location: str) -> str:
    parts = [p.strip() for p in (location or "").split(",") if p.strip()]
    return parts[-1] if parts else (location or "")


@langfuse_observe(name="run_structured_pipeline", as_type="span", capture_input=True, capture_output=True)
def run_structured_pipeline(request: dict) -> dict:
    try:
        notes = []
        cards = request.get("cards", []) or []
        location = request.get("location", "") or ""
        lat, lon = request.get("lat"), request.get("lon")
        radius_km = int(request.get("radius_km", 3) or 3)
        allow_web = bool(request.get("web_discounts", True))

        has_location = bool(location) or (lat is not None and lon is not None)
        meta = {"restaurant_source": "n/a", "origin": None, "restaurants_found": 0,
                "cards_recognised": [], "notes": notes}

        if not cards or not has_location:
            notes.append("Please provide at least one card and a location.")
            return {"request": request, "results_by_card": [], "meta": meta}

        cards_data = []
        for c in cards:
            try:
                cards_data.append(get_offers_for_card(c))
                meta["cards_recognised"].append(c)
            except Exception as exc:  # noqa: BLE001
                notes.append(f"Offer lookup failed for '{c}': {exc}")

        try:
            rmeta, restaurants = find_foodpanda_restaurants(
                location=location, lat=lat, lon=lon, radius_km=radius_km)
        except Exception as exc:  # noqa: BLE001
            notes.append(f"Restaurant lookup failed: {exc}")
            rmeta, restaurants = {"origin": None, "source": "unavailable"}, []

        meta["restaurant_source"] = rmeta.get("source", "n/a")
        meta["origin"] = rmeta.get("origin")
        meta["restaurants_found"] = len(restaurants)
        if not restaurants:
            notes.append("No active restaurants found for this location.")
            return {"request": request, "results_by_card": [], "meta": meta}

        try:
            tables = build_comparison(
                cards_data, restaurants, city=_city_from(location), allow_web=allow_web)
        except Exception as exc:  # noqa: BLE001
            notes.append(f"Comparison failed: {exc}")
            tables = []

        return {"request": request, "results_by_card": tables, "meta": meta}
    finally:
        flush_langfuse()
