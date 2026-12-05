"""Typed LangGraph state definition for AI2BI."""

from typing import Any, Literal, TypedDict


class AI2BIState(TypedDict, total=False):
    """Explicit state passed across LangGraph nodes."""

    request_id: str
    user_id: str
    session_id: str

    user_question: str
    normalized_question: str
    conversation_context: list[dict[str, Any]]

    intent: Literal["analytics", "clarification", "unsupported"]
    intent_reason: str

    kpi_candidates: list[dict[str, Any]]
    selected_kpis: list[dict[str, Any]]
    needs_clarification: bool
    clarification_question: str
    clarification_options: list[str]

    retrieved_schema: list[dict[str, Any]]
    allowed_tables: list[str]
    join_paths: list[dict[str, Any]]
    schema_prompt_context: str

    generated_sql: str
    sql_explanation: str
    sql_assumptions: list[str]

    validation_errors: list[str]
    repair_attempts: int
    sql_valid: bool

    query_columns: list[str]
    query_rows: list[list[Any]]
    execution_ms: int
    cache_hit: bool

    chart_spec: dict[str, Any]
    final_answer: str
    status: Literal["completed", "clarification_required", "rejected", "error"]
    error: str | None
