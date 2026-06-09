"""
tasks.py
========
Five tasks, wired with context so output flows:
    parse_request -> research_offers + find_restaurants -> compare_deals -> write_report
"""

from crewai import Task


def build_tasks(intake, offer_researcher, restaurant_scout, deal_comparator, report_writer):

    parse_request = Task(
        description=("Restate the request as a brief. Raw: '{raw_query}'. Cards: {cards}. "
                     "Location: {location}. List the cards and the location; note anything missing."),
        expected_output="A short brief: cards and location.",
        agent=intake,
    )

    research_offers = Task(
        description=("For EACH card ({cards}), use card_dining_offer_lookup to list the card's "
                     "currently-valid official partner discounts (with source). Use web_search "
                     "if a card is not cached."),
        expected_output="Per-card list of currently-valid official partner discounts with sources.",
        agent=offer_researcher, context=[parse_request],
    )

    find_restaurants = Task(
        description=("Find active restaurants near '{location}' using the "
                     "foodpanda_restaurant_finder tool. Return name, cuisine and distance."),
        expected_output="A list of active nearby restaurants.",
        agent=restaurant_scout, context=[parse_request],
    )

    compare_deals = Task(
        description=("Use the deal_comparator tool with cards='{cards}', location='{location}' to "
                     "build, per card, the comparison of currently-valid discounts from the card's "
                     "official programme, foodpanda, and golootlo for each nearby restaurant."),
        expected_output="Per-card comparison: restaurant -> card %, foodpanda %, golootlo %, and the best source.",
        agent=deal_comparator, context=[research_offers, find_restaurants],
    )

    write_report = Task(
        description=("Write the final answer for the user (cards: {cards}; near '{location}'). "
                     "For each card, highlight the restaurants with the best currently-valid discount "
                     "and which source gives it. Keep it friendly and skimmable; remind to verify on the link."),
        expected_output="A short markdown summary per card with the best current discounts and sources.",
        agent=report_writer, context=[compare_deals],
    )

    return [parse_request, research_offers, find_restaurants, compare_deals, write_report]
