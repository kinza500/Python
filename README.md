# 🍽️ Card Dining Discount Finder (Pakistan) — CrewAI Multi-Agent App

Enter your **location** and your **card names**. The app finds active restaurants
near you (from **foodpanda**) and, **for each card**, builds a comparison table of
the **currently-valid discount** at each restaurant from three sources:

1. **Card** — the card's official dining programme (valid on today's date)
2. **foodpanda** — the restaurant's foodpanda discount
3. **golootlo** — the restaurant's golootlo deal (valid on today's date)

Built for the assignment *"Build a CrewAI-Based Agentic Application with Tools,
Fallbacks, MCP Awareness, and Langfuse Observability."* Localised to **Pakistan**.

---

## 1. Use case & why it needs agents

Finding the best discount is several jobs: read each card's official offers
(with validity dates), list the restaurants you can actually order from near you,
and cross-check foodpanda and golootlo — then compare. Different sources, different
sites, real-time validity. A pipeline of specialised agents fits this far better
than a single prompt, which can't browse the card sites, the foodpanda listing,
and golootlo, or respect offer dates.

**Inputs: location + card names only.** (No cuisine or party-size filters.)

---

## 2. What it does

- **Active restaurants from foodpanda** near the chosen location (closed/inactive
  vendors are skipped).
- **Per-card tables.** Each card gets its **own** comparison table.
- **Three currently-valid sources per restaurant:** the card's official programme,
  foodpanda, and golootlo — each filtered to offers **valid on today's date**.
- **Best source highlighted** per restaurant for that card.
- **Exact card matching** (credit vs debit, specific product); uncached cards are
  looked up on the **web**, and each card+restaurant discount is taken from the
  cache or **searched live** on the card's site / golootlo.
- **Named map** of the restaurants.
- **Flexible location:** type it, use your **current location**, or **pick on a map**.

---

## 3. Architecture (5 agents)

```
            ┌──────────────────────┐
USER ──────►│ Request Intake       │  (cards + location)
            └──────────┬───────────┘
        ┌──────────────┴───────────────┐
        ▼                              ▼
┌──────────────────┐        ┌──────────────────────────┐
│ Card Offer       │        │ Restaurant Scout         │
│ Researcher       │        │ tool: foodpanda_finder   │
│ tools: card,web  │        └────────────┬─────────────┘
└────────┬─────────┘                     │
         │ offers (dated)                 │ active restaurants
         └───────────────┬────────────────┘
                         ▼
            ┌────────────────────────────┐
            │ Deal Comparator            │ per card: card vs foodpanda
            │ tools: deal_comparator,    │ vs golootlo (valid today)
            │        golootlo            │
            └─────────────┬──────────────┘
                          ▼
            ┌────────────────────────────┐
            │ Report Writer              │ ─► per-card summary
            └────────────────────────────┘
```

A deterministic `pipeline.py` (same tools) powers the GUI tables/map; the crew
runs alongside for the optional AI summary, with Langfuse tracing and fallback.

---

## 4. Tools (`tools/`) — custom tools doing the work

| Tool | Custom? | What it does |
|------|---------|--------------|
| `web_search` | wraps Serper/DDG | Live web search (used by the lookups below) |
| `card_dining_offer_lookup` | ✅ | Matches the exact card; returns its **date-valid** official partner offers; resolves the discount for a **specific restaurant** (cache → web) |
| `foodpanda_restaurant_finder` | ✅ | Fetches **active** restaurants near the location from **foodpanda**; gives each restaurant's foodpanda discount; cached fallback |
| `golootlo_discount_lookup` | ✅ | Checks **golootlo** for a **currently-valid** deal at a restaurant (cache → web) |
| `deal_comparator` | ✅ | Builds, per card, the comparison of card vs foodpanda vs golootlo for each restaurant |

Helpers: `utils.py` (date-validity, parsers, distance), `pipeline.py` (engine),
`intake/query_parser.py` (optional natural-language pre-fill).

Cached sample data (verify live): banks **HBL, UBL, MCB, Meezan, Standard
Chartered, Bank Alfalah, Faysal, Allied** with specific cards and **dated**
partner offers; **golootlo** deals; offline restaurants for Clifton/Gulberg/F-7.

---

## 5. Fallback (`fallback/fallback_handler.py`)

- **Tool level:** foodpanda → cached restaurants; card offer → cache → web → none;
  golootlo → cache → web → none; web_search → Serper → DuckDuckGo → empty.
- **Crew/LLM level:** primary model → retries → different-provider fallback →
  graceful message.
- **GUI level:** if the AI summary fails or no key is set, the tables/map still show.
- **Test:** `python test_fallback.py` forces the primary model to fail and recovers.

---

## 6. Langfuse Observability (`monitoring/langfuse_config.py`)

OpenTelemetry + OpenInference export CrewAI/LiteLLM traces to Langfuse: agent,
task and tool spans, LLM calls, errors, latency, tokens. Missing keys = disabled
(graceful). Free project at <https://cloud.langfuse.com>.

---

## 7. MCP Awareness

Each tool (card offers, foodpanda, golootlo, web search) could be exposed as an
MCP server, speaking the standard `tools/list` + `tools/call` protocol. Any
MCP-aware agent could then discover and call them without custom glue, new sources
(e.g. another deals platform) would be plug-and-play, and the agents would connect
via server URLs (e.g. `http://localhost:8000/mcp`) instead of importing local
classes.

---

## 8. Setup & Run (GUI)

```bash
git clone <your-repo-url>
cd card-dining-discount-finder
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                 # add at least one LLM key (optional for the GUI)

streamlit run streamlit_app.py        # or: python app.py
```

In the browser: enter your cards (one per line) and your location (type it, use
current location, or pick on the map), then **Compare discounts**. The radius and
the live-web toggle are in the sidebar.

> Map / current-location need `folium`, `streamlit-folium`, `streamlit-geolocation`
> (in requirements). Live foodpanda/golootlo/card lookups need internet (and ideally
> a `SERPER_API_KEY`); without them the app uses cached data.

---

## 9. Folder Structure

```
card-dining-discount-finder/
├── streamlit_app.py            # MAIN GUI
├── app.py                      # launcher -> opens the GUI
├── pipeline.py                 # deterministic engine (per-card tables)
├── utils.py                    # date-validity, parsers, distance
├── crew.py / agents.py / tasks.py   # 5-agent CrewAI workflow
├── config.py                   # env + LLM config
├── test_fallback.py            # forces a failure to prove fallback
├── intake/query_parser.py      # optional natural-language pre-fill
├── tools/
│   ├── card_offer_tool.py          # custom: exact card + dated official offers
│   ├── foodpanda_finder_tool.py    # custom: active restaurants from foodpanda
│   ├── golootlo_finder_tool.py     # custom: golootlo deal lookup (dated)
│   ├── deal_optimizer_tool.py      # custom: per-card 3-source comparison
│   ├── restaurant_finder_tool.py   # geocoding + cached restaurant fallback
│   └── web_search_tool.py          # web search (Serper -> DuckDuckGo)
├── fallback/fallback_handler.py
├── monitoring/langfuse_config.py
├── data/
│   ├── card_offers.json        # dated per-card partner offers
│   ├── golootlo_offers.json    # dated golootlo deals
│   └── sample_restaurants.json # offline foodpanda fallback (+ promos)
├── outputs/sample_result.md
├── requirements.txt
├── .env.example
└── README.md
```

---

## 10. Marking Scheme Map (100)

| Component | Marks | Where |
|-----------|------:|-------|
| Use case selection & clarity | 10 | §1 |
| CrewAI agent design | 15 | `agents.py`, §3 (5 agents) |
| Task & workflow design | 10 | `tasks.py`, §3 |
| Tool integration | 15 | `tools/`, §4 |
| Custom tool implementation | 10 | 4 custom tools, §4 |
| Fallback implementation | 15 | `fallback/`, tool/GUI fallbacks, `test_fallback.py`, §5 |
| Langfuse monitoring | 15 | `monitoring/`, §6 |
| MCP discussion | 5 | §7 |
| Code quality, docs, reproducibility | 5 | comments, README, requirements, .env.example |

---

## 11. Notes & Honesty

- Discounts are filtered to **today's date** using each offer's validity window.
- Cached card/golootlo data and the foodpanda promos are **illustrative samples**;
  the live lookups (foodpanda, golootlo, card sites) need internet and may change
  or rate-limit, so always verify on the source link shown.
- foodpanda's and golootlo's endpoints are unofficial; the app degrades to cache.
- This is a student learning project, not financial advice.
