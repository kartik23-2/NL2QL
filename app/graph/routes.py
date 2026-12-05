"""Conditional edge routing functions for the AI2BI LangGraph workflow."""

from typing import Literal

from app.graph.state import AI2BIState


def supervisor_route(state: AI2BIState) -> Literal["analytics", "unsupported"]:
    """Route validated analytics intents to KPI resolution and unsafe ones to formatter."""
    if state.get("intent") == "analytics":
        return "analytics"
    return "unsupported"


def kpi_route(state: AI2BIState) -> Literal["clarify", "continue"]:
    """Pause workflow when KPI ambiguity requires user clarification."""
    if state.get("needs_clarification"):
        return "clarify"
    return "continue"


def validation_route(
    state: AI2BIState,
    max_repair_attempts: int = 2,
) -> Literal["execute", "repair", "fail"]:
    """Route valid SQL to execution, or bounded invalid SQL to repair."""
    if state.get("sql_valid"):
        return "execute"
    attempts = int(state.get("repair_attempts", 0))
    if attempts < max_repair_attempts:
        return "repair"
    return "fail"


def execution_route(
    state: AI2BIState,
    max_repair_attempts: int = 2,
) -> Literal["done", "repair", "fail"]:
    """Route DB runtime errors to bounded repair or safe error termination."""
    if not state.get("error"):
        return "done"
    attempts = int(state.get("repair_attempts", 0))
    if attempts < max_repair_attempts:
        return "repair"
    return "fail"
