"""Compile the AI2BI LangGraph state machine."""

from functools import partial
from typing import Any

from langgraph.graph import END, START, StateGraph

from app.graph.nodes import GraphDependencies, make_nodes
from app.graph.routes import (
    execution_route,
    kpi_route,
    supervisor_route,
    validation_route,
)
from app.graph.state import AI2BIState


def build_ai2bi_graph(deps: GraphDependencies) -> Any:
    """Construct and compile the AI2BI LangGraph workflow."""
    nodes = make_nodes(deps)
    max_repairs = deps.settings.sql_max_repair_attempts

    builder = StateGraph(AI2BIState)
    for name, fn in nodes.items():
        builder.add_node(name, fn)

    builder.add_edge(START, "load_memory")
    builder.add_edge("load_memory", "supervisor")

    builder.add_conditional_edges(
        "supervisor",
        supervisor_route,
        {
            "analytics": "kpi_clarifier",
            "unsupported": "result_formatter",
        },
    )

    builder.add_conditional_edges(
        "kpi_clarifier",
        kpi_route,
        {
            "clarify": "ask_clarification",
            "continue": "schema_retriever",
        },
    )

    builder.add_edge("ask_clarification", "save_memory")
    builder.add_edge("schema_retriever", "coding_agent")
    builder.add_edge("coding_agent", "sql_validator")

    builder.add_conditional_edges(
        "sql_validator",
        partial(validation_route, max_repair_attempts=max_repairs),
        {
            "execute": "sql_executor",
            "repair": "repair_agent",
            "fail": "result_formatter",
        },
    )

    builder.add_edge("repair_agent", "sql_validator")

    builder.add_conditional_edges(
        "sql_executor",
        partial(execution_route, max_repair_attempts=max_repairs),
        {
            "done": "result_formatter",
            "repair": "repair_agent",
            "fail": "result_formatter",
        },
    )

    builder.add_edge("result_formatter", "save_memory")
    builder.add_edge("save_memory", END)

    return builder.compile()
