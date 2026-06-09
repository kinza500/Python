"""
crew.py
=======
Assembles the five agents and five tasks into a CrewAI Crew.

build_crew(llm) is a factory (not a ready-made object) so the fallback handler
can rebuild the whole crew on a different model if the primary one fails.

Process.sequential: tasks run in order, each feeding the next
(intake -> research + scout -> optimize -> write).
"""

from crewai import Crew, Process

from agents import build_agents
from tasks import build_tasks


def build_crew(llm) -> Crew:
    intake, researcher, scout, optimizer, writer = build_agents(llm)
    tasks = build_tasks(intake, researcher, scout, optimizer, writer)
    return Crew(
        agents=[intake, researcher, scout, optimizer, writer],
        tasks=tasks,
        process=Process.sequential,
        verbose=True,
    )
