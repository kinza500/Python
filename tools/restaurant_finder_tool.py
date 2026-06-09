"""
tools/restaurant_finder_tool.py
===============================
CUSTOM TOOL (built by me).

Finds restaurants near a location, with DISTANCE from the user and optional
filters (cuisine, halal-only, radius). Uses free OpenStreetMap services
(Nominatim geocoding + Overpass), and falls back to a local list if the map
service is unavailable.

Exposes:
  * find_restaurants() -> (origin, [restaurant dicts])   (used by the pipeline)
  * RestaurantFinderTool                                  (used by the agents)
"""

import json
from typing import Type

import requests
from pydantic import BaseModel, Field

from monitoring.langfuse_config import TracedBaseTool, langfuse_tool_observe
from config import DATA_DIR
from utils import haversine_km

USER_AGENT = "card-dining-discount-finder/2.0 (student project)"


def _geocode(location: str):
    try:
        resp = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": location, "format": "json", "limit": 1},
            headers={"User-Agent": USER_AGENT}, timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        if data:
            return {"lat": float(data[0]["lat"]), "lon": float(data[0]["lon"])}
    except Exception as exc:  # noqa: BLE001
        print(f"[restaurant_finder] Geocoding failed: {exc}")
    return None


def _overpass(lat, lon, radius_m):
    query = f"""
    [out:json][timeout:20];
    ( node["amenity"="restaurant"](around:{radius_m},{lat},{lon}); );
    out body 30;
    """
    try:
        resp = requests.post(
            "https://overpass-api.de/api/interpreter",
            data={"data": query}, headers={"User-Agent": USER_AGENT}, timeout=25,
        )
        resp.raise_for_status()
        out = []
        for el in resp.json().get("elements", []):
            tags = el.get("tags", {})
            name = tags.get("name")
            if not name:
                continue
            # Skip permanently closed / disused places.
            if any(k.split(":")[0] in ("disused", "was", "abandoned", "removed", "demolished", "closed")
                   for k in tags.keys()):
                continue
            if tags.get("opening_hours", "").strip().lower() in ("closed", "off"):
                continue
            if "closed" in name.lower():
                continue
            diet_halal = tags.get("diet:halal", "")
            out.append({
                "name": name,
                "cuisine": tags.get("cuisine", "unknown").replace(";", ", "),
                "lat": el.get("lat"), "lon": el.get("lon"),
                "address": tags.get("addr:street", "") or "",
                "halal": diet_halal != "no",  # assume halal unless explicitly 'no'
            })
        return out
    except Exception as exc:  # noqa: BLE001
        print(f"[restaurant_finder] Overpass failed: {exc}")
        return []


def _fallback(location: str):
    try:
        with open(DATA_DIR / "sample_restaurants.json", "r", encoding="utf-8") as f:
            data = json.load(f).get("locations", {})
    except Exception as exc:  # noqa: BLE001
        print(f"[restaurant_finder] Could not read fallback file: {exc}")
        return []
    loc = (location or "").lower()
    for keyword, restaurants in data.items():
        if keyword != "default" and keyword in loc:
            chosen = restaurants
            break
    else:
        chosen = data.get("default", [])
    # mark all fallback rows as halal=True (typical in Pakistan) if not present
    for r in chosen:
        r.setdefault("halal", True)
    return chosen


@langfuse_tool_observe(name="restaurant_finder")
def find_restaurants(location=None, radius_km=3, cuisines=None, halal_only=False, lat=None, lon=None):
    """
    Returns (origin, restaurants).

    Location can be given EITHER as a text string (we geocode it) OR as explicit
    lat/lon coordinates (from the map picker or the browser's current location).
    origin     : {"lat","lon"} or None
    restaurants: dicts with name, cuisine, lat, lon, address, halal, distance_km.
    """
    cuisines = [c.lower() for c in (cuisines or [])]

    # Origin: prefer explicit coordinates; otherwise geocode the text.
    if lat is not None and lon is not None:
        origin = {"lat": float(lat), "lon": float(lon)}
    else:
        origin = _geocode(location) if location else None
    used_source = "OpenStreetMap (live)"

    restaurants = []
    if origin:
        restaurants = _overpass(origin["lat"], origin["lon"], int(radius_km * 1000))
    if not restaurants:
        # Offline fallback. Match cached rows by location keyword if we have text;
        # otherwise use the default list (distances still computed from origin).
        restaurants = _fallback(location or "")
        used_source = "offline cache (fallback)"

    enriched = []
    for r in restaurants:
        dist = haversine_km(origin["lat"], origin["lon"], r.get("lat"), r.get("lon")) if origin else None
        # filters
        if cuisines and not any(c in (r.get("cuisine", "").lower()) for c in cuisines):
            continue
        if halal_only and r.get("halal") is False:
            continue
        if dist is not None and dist > radius_km:
            continue
        rr = dict(r)
        rr["distance_km"] = dist
        enriched.append(rr)

    # sort: known distances first (ascending), unknowns last
    enriched.sort(key=lambda x: (x["distance_km"] is None, x["distance_km"] or 0))
    return {"origin": origin, "source": used_source}, enriched


class RestaurantFinderInput(BaseModel):
    location: str = Field(..., description="Place to search near, e.g. 'Gulberg, Lahore'.")
    radius_km: int = Field(3, description="Search radius in km (default 3).")


class RestaurantFinderTool(TracedBaseTool):
    name: str = "restaurant_finder"
    description: str = (
        "Find restaurants near a location using OpenStreetMap. Input a location "
        "and optional radius in km. Returns nearby restaurants with cuisine, "
        "address and distance. Falls back to a local list if maps are unavailable."
    )
    args_schema: Type[BaseModel] = RestaurantFinderInput

    def _run(self, location: str, radius_km: int = 3) -> str:
        meta, restaurants = find_restaurants(location, radius_km)
        if not restaurants:
            return f"No restaurants found near '{location}'."
        lines = [f"Restaurants near '{location}' (source: {meta['source']}):"]
        for r in restaurants[:15]:
            d = f"{r['distance_km']} km" if r.get("distance_km") is not None else "distance n/a"
            lines.append(f"- {r['name']} | cuisine: {r.get('cuisine','unknown')} | {d} | {r.get('address') or 'address n/a'}")
        return "\n".join(lines)
