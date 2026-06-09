"""
agents.py
=========
Five CrewAI agents for the location+cards comparison workflow.

  1. Request Intake     - reads the request (cards + location).
  2. Card Offer Researcher - the card's official, currently-valid partner offers.
  3. Restaurant Scout   - active restaurants from foodpanda near the location.
  4. Deal Comparator    - per card, compares card vs foodpanda vs golootlo discounts.
  5. Report Writer      - friendly summary.
"""

from crewai import Agent

from tools.card_offer_tool import CardOfferTool
from tools.foodpanda_finder_tool import FoodpandaFinderTool
from tools.golootlo_finder_tool import GolootloFinderTool
from tools.deal_optimizer_tool import DealOptimizerTool
from tools.web_search_tool import WebSearchTool


def build_agents(llm):
    card_tool = CardOfferTool()
    restaurant_tool = FoodpandaFinderTool()
    golootlo_tool = GolootloFinderTool()
    comparator_tool = DealOptimizerTool()
    search_tool = WebSearchTool()

    intake = Agent(
        role="Request Intake Specialist",
        goal=("Restate the request clearly: the list of cards and the location. "
              "Raw request: '{raw_query}'. Cards: {cards}; location: {location}."),
        backstory="You turn a human request into a clean brief and note anything missing.",
        tools=[], llm=llm, verbose=True, allow_delegation=False,
    )

    offer_researcher = Agent(
        role="Card Dining Offer Researcher",
        goal=("For each of the user's cards ({cards}), find the card's official, "
              "currently-valid dining partner discounts and source links."),
        backstory="A rewards analyst who prefers official sources, respects offer validity dates, and never invents discounts.",
        tools=[card_tool, search_tool], llm=llm, verbose=True, allow_delegation=False,
    )

    restaurant_scout = Agent(
        role="Local Restaurant Scout",
        goal="Find active restaurants on foodpanda near '{location}' with distance.",
        backstory="A local-knowledge specialist who pulls currently-open restaurants from foodpanda.",
        tools=[restaurant_tool], llm=llm, verbose=True, allow_delegation=False,
    )

    deal_comparator = Agent(
        role="Discount Comparator",
        goal=("For the user's cards ({cards}) near '{location}', use the deal_comparator "
              "tool to compare, per card and per restaurant, the currently-valid discount "
              "from the card's official programme, foodpanda, and golootlo. You may use "
              "the golootlo tool to double-check specific restaurants."),
        backstory="An analyst who cross-checks three sources and is honest about validity and uncertainty.",
        tools=[comparator_tool, golootlo_tool], llm=llm, verbose=True, allow_delegation=False,
    )

    report_writer = Agent(
        role="Discount Report Writer",
        goal=("Summarise, per card, where to get the best currently-valid discount near "
              "'{location}' and via which source (card / foodpanda / golootlo). Remind the "
              "user to verify on the source link."),
        backstory="A concise writer who turns the comparison into something actionable in 30 seconds.",
        tools=[], llm=llm, verbose=True, allow_delegation=False,
    )

    return intake, offer_researcher, restaurant_scout, deal_comparator, report_writer
