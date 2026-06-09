"""
tools/deal_optimizer_tool.py
============================
CUSTOM TOOL (built by me).

Builds, for EACH card, a comparison table over nearby restaurants with three
currently-valid discount sources:
    - Card    : the card's official programme discount at that restaurant (today)
    - foodpanda: the restaurant's foodpanda discount (from foodpanda)
    - golootlo : the restaurant's golootlo deal (today)

No amounts / party size (removed by request) - the focus is the discounts.

Exposes build_comparison() (structured, per card) and DealOptimizerTool.
"""

from datetime import date
from typing import Type

from pydantic import BaseModel, Field

from monitoring.langfuse_config import TracedBaseTool, langfuse_tool_observe


@langfuse_tool_observe(name="deal_comparator")
def build_comparison(cards_data: list, restaurants: list, city: str = "",
                     allow_web: bool = True, max_restaurants: int = 10) -> list:
    """Return a list of per-card tables:
       [{card, bank, source, exact_match, rows:[{restaurant, distance_km, lat, lon,
         card_pct, card_valid, card_source, fp_pct, golootlo_pct, golootlo_deal,
         golootlo_source, best_pct, best_source_name}]}]"""
    from tools.card_offer_tool import card_discount_for_restaurant
    from tools.golootlo_finder_tool import get_golootlo_discount

    today = date.today()
    subset = restaurants[:max_restaurants]

    # Precompute restaurant-level sources (same regardless of card).
    golootlo, foodpanda = {}, {}
    for r in subset:
        golootlo[r["name"]] = get_golootlo_discount(r["name"], city, allow_web, today)
        foodpanda[r["name"]] = int(r.get("fp_vendor_pct", 0) or 0)

    tables = []
    for c in cards_data:
        if not c.get("found"):
            continue
        rows = []
        for r in subset:
            cd = card_discount_for_restaurant(c, r["name"], city, allow_web, today)
            g = golootlo[r["name"]]
            fp = foodpanda[r["name"]]
            # best source for this restaurant with this card
            options = [("Card", cd["pct"]), ("foodpanda", fp), ("golootlo", g["pct"])]
            best_name, best_pct = max(options, key=lambda x: x[1])
            rows.append({
                "restaurant": r["name"], "distance_km": r.get("distance_km"),
                "lat": r.get("lat"), "lon": r.get("lon"),
                "card_pct": cd["pct"], "card_valid": cd.get("valid"), "card_source": cd.get("source"),
                "fp_pct": fp,
                "golootlo_pct": g["pct"], "golootlo_deal": g.get("deal"), "golootlo_source": g.get("source"),
                "best_source": best_name if best_pct > 0 else "none", "best_pct": best_pct,
            })
        tables.append({
            "card": c.get("matched_card") or c.get("card"),
            "bank": c.get("bank_display"), "source": c.get("source"),
            "exact_match": c.get("exact_match", False), "rows": rows,
        })
    return tables


class DealOptimizerInput(BaseModel):
    cards: str = Field(..., description="Cards, comma-separated (e.g. 'HBL Credit Card, MCB Credit Card').")
    location: str = Field(..., description="Location, e.g. 'Clifton, Karachi'.")


class DealOptimizerTool(TracedBaseTool):
    name: str = "deal_comparator"
    description: str = (
        "Given the user's cards and location, find nearby active restaurants and "
        "build, per card, a comparison of the currently-valid discount from the "
        "card's official programme, foodpanda, and golootlo for each restaurant."
    )
    args_schema: Type[BaseModel] = DealOptimizerInput

    def _run(self, cards: str, location: str) -> str:
        from pipeline import run_structured_pipeline
        card_list = [c.strip() for c in cards.replace("\n", ",").split(",") if c.strip()]
        out = run_structured_pipeline({"cards": card_list, "location": location, "web_discounts": True})
        tables = out["results_by_card"]
        if not tables:
            return f"No comparison could be built near '{location}'."
        lines = [f"COMPARISON near {location} (source: {out['meta']['restaurant_source']}):"]
        for t in tables:
            lines.append(f"\n=== {t['card']} ===")
            for row in t["rows"]:
                lines.append(
                    f"  {row['restaurant']}: card {row['card_pct']}% | "
                    f"foodpanda {row['fp_pct']}% | golootlo {row['golootlo_pct']}% "
                    f"(best: {row['best_source']} {row['best_pct']}%)")
        return "\n".join(lines)
