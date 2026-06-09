"""
streamlit_app.py
================
The MAIN interface (GUI).  Run:  streamlit run streamlit_app.py

Inputs: just LOCATION and CARD NAMES.
Output: one comparison TABLE PER CARD over nearby active (foodpanda) restaurants,
showing the currently-valid discount from three sources:
    - Card     : the card's official programme (today)
    - foodpanda: the restaurant's foodpanda discount
    - golootlo  : the restaurant's golootlo deal (today)
The map marks each restaurant by name.
"""

import path_setup  # noqa: F401, E402 - project root on sys.path

import pandas as pd
import streamlit as st

from config import build_llms, keys_summary
from crew import build_crew
from fallback.fallback_handler import run_with_fallback
from monitoring.langfuse_config import setup_langfuse
from pipeline import run_structured_pipeline

st.set_page_config(page_title="Card Dining Discount Finder", page_icon="bank", layout="wide")

if "langfuse_on" not in st.session_state:
    st.session_state.langfuse_on = setup_langfuse()

if "last_results" not in st.session_state:
    st.session_state.last_results = None

if "last_request" not in st.session_state:
    st.session_state.last_request = None

PK_DEFAULT_CENTER = [24.8607, 67.0011]


def _geocode_safe(text):
    try:
        from tools.restaurant_finder_tool import _geocode
        o = _geocode(text)
        return [o["lat"], o["lon"]] if o else None
    except Exception:  # noqa: BLE001
        return None


def _pct(p):
    return f"{p}%" if p else "0% (none)"


def card_table(rows):
    df = pd.DataFrame([{
        "Restaurant": x["restaurant"],
        "Distance": (f"{x['distance_km']} km" if x["distance_km"] is not None else "-"),
        "Card discount": _pct(x["card_pct"]),
        "foodpanda discount": _pct(x["fp_pct"]),
        "golootlo discount": _pct(x["golootlo_pct"]),
        "Best": (f"{x['best_source']} ({x['best_pct']}%)" if x["best_pct"] else "none"),
    } for x in rows])
    st.dataframe(df, use_container_width=True, hide_index=True)


def results_map(tables, origin):
    seen, valid = set(), []
    for t in tables:
        for r in t["rows"]:
            if r.get("lat") and r.get("lon") and r["restaurant"] not in seen:
                seen.add(r["restaurant"]); valid.append(r)
    if not valid:
        st.caption("No map coordinates available (offline fallback data).")
        return
    try:
        import folium
        from streamlit_folium import st_folium
        center = [origin["lat"], origin["lon"]] if origin else [valid[0]["lat"], valid[0]["lon"]]
        fmap = folium.Map(location=center, zoom_start=14)
        if origin:
            folium.Marker(center, tooltip="You", icon=folium.Icon(color="blue", icon="user")).add_to(fmap)
        for r in valid:
            folium.CircleMarker([r["lat"], r["lon"]], radius=6, color="#c0392b", fill=True,
                                fill_opacity=0.9, tooltip=r["restaurant"]).add_to(fmap)
            folium.map.Marker([r["lat"], r["lon"]], icon=folium.DivIcon(html=(
                f"<div style='font-size:11px;font-weight:600;color:#1a1a1a;"
                f"white-space:nowrap;transform:translate(9px,-9px)'>{r['restaurant']}</div>"))).add_to(fmap)
        st_folium(fmap, height=420, use_container_width=True)
    except ImportError:
        st.map(pd.DataFrame([{"lat": r["lat"], "lon": r["lon"]} for r in valid]))


def clear_results():
    st.session_state.last_results = None
    st.session_state.last_request = None


# ---------------------------------------------------------------- sidebar ----
with st.sidebar:
    st.header("Settings")
    st.caption("Configured services")
    for name, ok in keys_summary().items():
        st.write(f"{'[on]' if ok else '[off]'} {name}")
    st.divider()
    radius_km = st.slider("Search radius (km)", 1, 10, 3, key="radius_km", on_change=clear_results)
    web_discounts = st.checkbox("Search web for live discounts", value=True,
                                help="Live-check the card site and golootlo per restaurant. Needs internet; slower.",
                                key="web_discounts", on_change=clear_results)
    run_ai = st.checkbox("Generate AI assistant summary (CrewAI)", value=False,
                         key="run_ai", on_change=clear_results)
    st.caption("All keys optional - app falls back to cached data and rules.")

# ---------------------------------------------------------------- header ----
st.title("Card Dining Discount Finder")
st.caption("Enter your location and cards. Get one table per card comparing the card, foodpanda, and golootlo discounts (valid today) at nearby restaurants.")

# ---- cards ----
default_cards = "HBL Credit Card\nStandard Chartered Credit Card"
cards_text = st.text_area("Your cards (one per line)", value=default_cards, height=100,
                          help="Exact card type matters. Uncached cards are looked up on the web.",
                          key="cards_text", on_change=clear_results)
cards = [c.strip() for c in cards_text.splitlines() if c.strip()]

# ---- location ----
st.subheader("Location")
loc_mode = st.radio("Set your location by",
                    ["Search / type", "Use my current location", "Pick on map"], horizontal=True,
                    key="loc_mode", on_change=clear_results)
location_str, lat, lon = "", None, None

if loc_mode == "Search / type":
    location_str = st.text_input("Location", value="Clifton, Karachi",
                                 key="location_str", on_change=clear_results)
elif loc_mode == "Use my current location":
    try:
        from streamlit_geolocation import streamlit_geolocation
        st.caption("Click the location icon and allow access in your browser.")
        loc = streamlit_geolocation()
        if loc and loc.get("latitude") is not None:
            lat, lon = loc["latitude"], loc["longitude"]
            st.session_state["coords"] = (lat, lon)
            st.success(f"Using your current location: {lat:.4f}, {lon:.4f}")
        elif st.session_state.get("coords"):
            lat, lon = st.session_state["coords"]
            st.info(f"Last detected location: {lat:.4f}, {lon:.4f}")
    except ImportError:
        st.warning("Install `streamlit-geolocation` for this option. Type a location instead:")
        location_str = st.text_input("Location", value="Clifton, Karachi",
                                     key="location_str", on_change=clear_results)
elif loc_mode == "Pick on map":
    try:
        import folium
        from streamlit_folium import st_folium
        search = st.text_input("Search an area to centre the map (optional)",
                               value="Karachi",
                               key="map_search", on_change=clear_results)
        center = _geocode_safe(search) or st.session_state.get("picked") or PK_DEFAULT_CENTER
        m = folium.Map(location=center, zoom_start=13)
        if st.session_state.get("picked"):
            folium.Marker(st.session_state["picked"], tooltip="Your pin",
                          icon=folium.Icon(color="red")).add_to(m)
        st.caption("Click on the map to drop a pin.")
        map_data = st_folium(m, height=360, use_container_width=True)
        clicked = (map_data or {}).get("last_clicked")
        if clicked:
            st.session_state["picked"] = [clicked["lat"], clicked["lng"]]
            clear_results()
        if st.session_state.get("picked"):
            lat, lon = st.session_state["picked"]
            st.success(f"Pinned location: {lat:.4f}, {lon:.4f}")
        else:
            st.info("No pin yet - click the map to choose a point.")
    except ImportError:
        st.warning("Install `folium` + `streamlit-folium` for the map. Type a location instead:")
        location_str = st.text_input("Location", value="Karachi",
                                     key="location_str", on_change=clear_results)

run = st.button("Compare discounts", type="primary", use_container_width=True, key="compare")

# ---------------------------------------------------------------- run ----
if run:
    cards = [c.strip() for c in cards_text.splitlines() if c.strip()]
    has_location = bool(location_str) or (lat is not None and lon is not None)
    if not cards or not has_location:
        st.warning("Please enter at least one card and a location.")
        st.stop()

    request = {"cards": cards, "location": location_str, "lat": lat, "lon": lon,
               "radius_km": radius_km, "web_discounts": web_discounts}

    with st.spinner("Finding active restaurants and checking card sites, foodpanda, and golootlo for valid discounts..."):
        out = run_structured_pipeline(request)

    st.session_state.last_results = out
    st.session_state.last_request = request

    tables, meta = out["results_by_card"], out["meta"]
    st.caption(
        f"Active restaurants: {meta['restaurants_found']} (source: {meta['restaurant_source']}) | "
        f"Cards: {', '.join(meta['cards_recognised']) or 'none'} | "
        f"Langfuse: {'on' if st.session_state.langfuse_on else 'off'}")
    for n in meta["notes"]:
        st.info(n)
    if not tables:
        st.error("No comparison to show. Try a different card or a broader radius.")
        st.stop()

    st.subheader("Map of restaurants")
    results_map(tables, meta.get("origin"))

    for t in tables:
        st.subheader(f"{t['card']}")
        if not t.get("exact_match"):
            st.caption("(closest matching card used - confirm the exact card)")
        st.caption(f"Discounts valid today. Card source: {t.get('source')}")
        card_table(t["rows"])

    if run_ai:
        st.divider()
        st.subheader("AI assistant summary (CrewAI)")
        crew_location = location_str or f"({lat:.4f}, {lon:.4f})"
        with st.spinner("Running the multi-agent crew..."):
            try:
                primary_llm, fallback_llm = build_llms()
                ai = run_with_fallback(
                    build_crew_fn=build_crew,
                    inputs={"raw_query": "", "cards": ", ".join(cards), "location": crew_location},
                    primary_llm=primary_llm, fallback_llm=fallback_llm, max_retries=2)
                st.markdown(ai.output)
                st.caption(f"Model: {'FALLBACK' if ai.used_fallback else 'PRIMARY'} | attempts: {ai.attempts}")
            except Exception as exc:  # noqa: BLE001
                st.warning(f"AI summary unavailable (the tables above are still valid): {exc}")
elif st.session_state.last_results:
    out = st.session_state.last_results
    tables, meta = out["results_by_card"], out["meta"]
    st.caption(
        f"Active restaurants: {meta['restaurants_found']} (source: {meta['restaurant_source']}) | "
        f"Cards: {', '.join(meta['cards_recognised']) or 'none'} | "
        f"Langfuse: {'on' if st.session_state.langfuse_on else 'off'}")
    for n in meta["notes"]:
        st.info(n)

    st.subheader("Map of restaurants")
    results_map(tables, meta.get("origin"))

    for t in tables:
        st.subheader(f"{t['card']}")
        if not t.get("exact_match"):
            st.caption("(closest matching card used - confirm the exact card)")
        st.caption(f"Discounts valid today. Card source: {t.get('source')}")
        card_table(t["rows"])

    if run_ai:
        st.divider()
        st.subheader("AI assistant summary (CrewAI)")
        crew_location = location_str or f"({lat:.4f}, {lon:.4f})"
        with st.spinner("Running the multi-agent crew..."):
            try:
                primary_llm, fallback_llm = build_llms()
                ai = run_with_fallback(
                    build_crew_fn=build_crew,
                    inputs={"raw_query": "", "cards": ", ".join(cards), "location": crew_location},
                    primary_llm=primary_llm, fallback_llm=fallback_llm, max_retries=2)
                st.markdown(ai.output)
                st.caption(f"Model: {'FALLBACK' if ai.used_fallback else 'PRIMARY'} | attempts: {ai.attempts}")
            except Exception as exc:  # noqa: BLE001
                st.warning(f"AI summary unavailable (the tables above are still valid): {exc}")
