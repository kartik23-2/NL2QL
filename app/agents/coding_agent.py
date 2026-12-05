"""Coding and bounded SQL repair agent wrappers."""

from app.retrieval.schema_loader import KPIDefinition
from app.retrieval.schema_retriever import RetrievedSchemaContext
from app.sql.generator import SQLGenerator
from app.sql.models import SQLGeneration


class CodingAgent:
    """Generates initial PostgreSQL queries from retrieved schema and KPIs."""

    def __init__(self, generator: SQLGenerator) -> None:
        self.generator = generator

    async def run(
        self,
        question: str,
        kpis: list[KPIDefinition],
        schema_context: RetrievedSchemaContext,
        conversation_summary: str = "",
    ) -> SQLGeneration:
        """Generate structured SQL and assumptions."""
        return await self.generator.generate(
            question=question,
            kpis=kpis,
            schema_context=schema_context,
            conversation_summary=conversation_summary,
        )


class RepairAgent:
    """Attempts bounded SQL repair using sanitized validation or DB errors."""

    def __init__(self, generator: SQLGenerator) -> None:
        self.generator = generator

    async def run(
        self,
        question: str,
        previous_sql: str,
        sanitized_error: str,
        kpis: list[KPIDefinition],
        schema_context: RetrievedSchemaContext,
        attempt: int,
        max_attempts: int,
    ) -> SQLGeneration:
        """Regenerate a corrected SQL query for the failed attempt."""
        return await self.generator.repair(
            question=question,
            previous_sql=previous_sql,
            sanitized_error=sanitized_error,
            kpis=kpis,
            schema_context=schema_context,
            attempt=attempt,
            max_attempts=max_attempts,
        )
