"""Structured PostgreSQL SQL generator and bounded repair prompts."""

from app.llm.base import LLMProvider
from app.retrieval.schema_loader import KPIDefinition
from app.retrieval.schema_retriever import RetrievedSchemaContext
from app.sql.models import SQLGeneration

CODING_SYSTEM_PROMPT = """You generate PostgreSQL SELECT queries for RetailPulse analytics.

STRICT RULES:
1. Generate exactly ONE PostgreSQL SELECT query (CTEs via WITH are allowed).
2. Use ONLY the supplied tables and columns from schema `analytics`.
3. Use ONLY the supplied join relationships; never invent foreign keys.
4. Never use INSERT, UPDATE, DELETE, MERGE, DROP, ALTER, CREATE, GRANT, REVOKE,
   COPY, CALL, DO, or transaction statements.
5. Apply the supplied KPI formulas and filter hints accurately.
6. Use explicit table aliases and qualify column names cleanly.
7. Include LIMIT 500 or fewer for row-level output.
8. Prefer half-open date intervals: date >= start AND date < end.
9. State at most 2 brief assumptions and a 1-sentence explanation.
"""


def _format_kpis_for_prompt(kpis: list[KPIDefinition]) -> str:
    if not kpis:
        return "No pre-selected KPI; derive aggregation strictly from supplied schema."
    blocks = []
    for kpi in kpis:
        hint = f"\n  Filter hint: {kpi.filter_hint}" if kpi.filter_hint else ""
        blocks.append(
            f"- {kpi.name} ({kpi.display_name}): {kpi.description}\n"
            f"  Formula: {kpi.formula.strip()}{hint}"
        )
    return "\n".join(blocks)


class SQLGenerator:
    """Generates and repairs PostgreSQL analytics queries via LLMProvider."""

    def __init__(self, llm: LLMProvider) -> None:
        self.llm = llm

    async def generate(
        self,
        question: str,
        kpis: list[KPIDefinition],
        schema_context: RetrievedSchemaContext,
        conversation_summary: str = "",
    ) -> SQLGeneration:
        """Generate structured PostgreSQL SQL from resolved KPIs and schema RAG context."""
        context_block = (
            f"\nCONVERSATION CONTEXT:\n{conversation_summary}\n"
            if conversation_summary
            else ""
        )
        user_prompt = (
            f"QUESTION:\n{question}\n"
            f"{context_block}\n"
            f"SELECTED KPI DEFINITIONS:\n{_format_kpis_for_prompt(kpis)}\n\n"
            f"{schema_context.format_for_prompt()}"
        )
        return await self.llm.structured_generate(
            system_prompt=CODING_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            output_schema=SQLGeneration,
        )

    async def repair(
        self,
        question: str,
        previous_sql: str,
        sanitized_error: str,
        kpis: list[KPIDefinition],
        schema_context: RetrievedSchemaContext,
        attempt: int,
        max_attempts: int,
    ) -> SQLGeneration:
        """Regenerate a corrected PostgreSQL query given a sanitized error."""
        user_prompt = (
            f"REPAIR ATTEMPT {attempt}/{max_attempts}\n\n"
            f"QUESTION:\n{question}\n\n"
            f"PREVIOUS INVALID SQL:\n{previous_sql}\n\n"
            f"ERROR TO FIX:\n{sanitized_error}\n"
            "Verify every qualified column against the table column lists below and join "
            "any required dimension table using APPROVED JOIN PATHS.\n\n"
            f"SELECTED KPI DEFINITIONS:\n{_format_kpis_for_prompt(kpis)}\n\n"
            f"{schema_context.format_for_prompt()}"
        )
        return await self.llm.structured_generate(
            system_prompt=CODING_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            output_schema=SQLGeneration,
        )
