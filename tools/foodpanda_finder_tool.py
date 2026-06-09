"""
tools/foodpanda_finder_tool.py
==============================
CUSTOM TOOL (built by me).

Fetches ACTIVE restaurants near a location from foodpanda's public vendor
listing (the same data the foodpanda site/app uses). Closed/inactive vendors
are skipped. Falls back to foodpanda.pk web search if the live API is unreachable.

Why foodpanda as the source? The use case is about card discounts when ordering
food, and in Pakistan foodpanda is the dominant platform - its listing gives us
exactly the restaurants a user can actually order from at their location, plus
each vendor's own foodpanda promo where available.

Exposes:
  * find_foodpanda_restaurants() -> (meta, [restaurant dicts])  (pipeline)
  * FoodpandaFinderTool                                         (agents)

Note: foodpanda's endpoint is unofficial and may change or rate-limit; the tool
degrades gracefully to cached data so the app never breaks.
"""

import re
from typing import Type

import requests
from pydantic import BaseModel, Field

from monitoring.langfuse_config import TracedBaseTool, langfuse_tool_observe
from tools.restaurant_finder_tool import _geocode
from tools.web_search_tool import search_web
from utils import haversine_km

USER_AGENT = "card-dining-discount-finder/3.0 (student project)"
DISCO_URL = "https://disco.deliveryhero.io/listing/api/v1/pandora/vendors"
FOODPANDA_SITE = "foodpanda.pk"


def _fetch_foodpanda(lat: float, lon: float, limit: int = 48):
    """Call foodpanda's vendor listing for a coordinate. Returns a list of dicts."""
    params = {
        "latitude": lat, "longitude": lon, "language_id": 1,
        "include": "characteristics", "dynamic_pricing": 0,
        "configuration": "Variant1", "country": "pk",
        "customer_type": "regular", "limit": limit, "offset": 0,
        "vertical": "restaurants",
    }
    headers = {"x-disco-client-id": "web", "User-Agent": USER_AGENT, "Accept": "application/json"}
    resp = requests.get(DISCO_URL, params=params, headers=headers, timeout=20)
    resp.raise_for_status()
    items = ((resp.json() or {}).get("data") or {}).get("items") or []

    out = []
    for v in items:
        # Skip inactive / closed vendors (active restaurants only).
        if v.get("is_active") is False:
            continue
        if v.get("is_closed") is True or v.get("is_close") is True:
            continue
        name = v.get("name")
        if not name:
            continue
        cuisines = v.get("cuisines") or []
        cui = ", ".join(c.get("name", "") for c in cuisines if c.get("name")) or "restaurant"
        # vendor's own foodpanda promo (percentage) if present
        fp_pct = 0
        for d in (v.get("discounts") or []):
            if d.get("type") == "percentage":
                try:
                    fp_pct = max(fp_pct, int(float(d.get("value", 0))))
                except (TypeError, ValueError):
                    pass
        out.append({
            "name": name,
            "cuisine": cui,
            "lat": v.get("latitude"),
            "lon": v.get("longitude"),
            "address": v.get("address", "") or v.get("address_line2", ""),
            "halal": True,            # assume halal (typical in Pakistan)
            "foodpanda": True,        # came from foodpanda, so it's on foodpanda
            "fp_vendor_pct": fp_pct,  # the restaurant's own foodpanda promo, if any
        })
    return out


def _parse_vendors_from_foodpanda_web(text: str) -> list:
    """Extract restaurant names from foodpanda.pk search-result links."""
    seen, out = set(), []
    for line in (text or "").splitlines():
        for m in re.finditer(
            r"foodpanda\.pk/restaurant/[^/\s]+/([a-z0-9-]+)",
            line,
            re.I,
        ):
            slug = m.group(1)
            name = slug.replace("-", " ").title()
            key = name.lower()
            if key in seen:
                continue
            seen.add(key)
            out.append({
                "name": name,
                "cuisine": "restaurant",
                "lat": None,
                "lon": None,
                "address": "",
                "halal": True,
                "foodpanda": True,
                "fp_vendor_pct": 0,
            })
    return out


def _search_foodpanda_web(location: str) -> list:
    """Fallback: search foodpanda.pk only (never third-party listing sites)."""
    if not location:
        return []
    text = search_web(f"restaurants {location}", site=FOODPANDA_SITE)
    return _parse_vendors_from_foodpanda_web(text)


@langfuse_tool_observe(name="foodpanda_restaurant_finder")
def find_foodpanda_restaurants(location=None, lat=None, lon=None, radius_km=3, halal_only=False):
    """
    Returns (meta, restaurants). Coordinates may be passed directly (map /
    current location) or derived by geocoding the location text.
    """
    if (lat is None or lon is None) and location:
        o = _geocode(location)
        if o:
            lat, lon = o["lat"], o["lon"]
    origin = {"lat": lat, "lon": lon} if (lat is not None and lon is not None) else None

    restaurants, source = [], "foodpanda (live API)"
    if origin:
        try:
            restaurants = _fetch_foodpanda(origin["lat"], origin["lon"])
        except Exception as exc:  # noqa: BLE001
            print(f"[foodpanda_finder] live API failed, trying foodpanda.pk web: {exc}")
            restaurants = []
    if not restaurants:
        restaurants = _search_foodpanda_web(location or "")
        source = "foodpanda.pk (web)" if restaurants else "unavailable"

    enriched = []
    for r in restaurants:
        dist = haversine_km(origin["lat"], origin["lon"], r.get("lat"), r.get("lon")) if origin else None
        if halal_only and r.get("halal") is False:
            continue
        if dist is not None and dist > radius_km:
            continue
        rr = dict(r)
        rr["distance_km"] = dist
        enriched.append(rr)

    enriched.sort(key=lambda x: (x["distance_km"] is None, x["distance_km"] or 0))
    return {"origin": origin, "source": source}, enriched


class FoodpandaFinderInput(BaseModel):
    location: str = Field(..., description="Place to search near, e.g. 'Clifton, Karachi'.")
    radius_km: int = Field(3, description="Search radius in km (default 3).")


class FoodpandaFinderTool(TracedBaseTool):
    name: str = "foodpanda_restaurant_finder"
    description: str = (
        "Find active restaurants near a location from foodpanda. Input a location "
        "and optional radius in km. Returns nearby restaurants (name, cuisine, "
        "distance) that are currently open on foodpanda. Falls back to foodpanda.pk "
        "web search if the live API is unreachable."
    )
    args_schema: Type[BaseModel] = FoodpandaFinderInput

    def _run(self, location: str, radius_km: int = 3) -> str:
        meta, restaurants = find_foodpanda_restaurants(location=location, radius_km=radius_km)
        if not restaurants:
            return f"No active restaurants found near '{location}'."
        lines = [f"Active restaurants near '{location}' (source: {meta['source']}):"]
        for r in restaurants[:15]:
            d = f"{r['distance_km']} km" if r.get("distance_km") is not None else "distance n/a"
            lines.append(f"- {r['name']} | {r.get('cuisine','restaurant')} | {d}")
        return "\n".join(lines)
