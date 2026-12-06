"""Read-only PostgreSQL query executor with timeout and error sanitization."""

import re
import time
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.config import Settings
from app.sql.models import ExecutionResult

_DSN_RE = re.compile(r"postgresql(?:\+asyncpg)?://[^\s]+")


class SQLExecutionError(RuntimeError):
    """Raised when a read-only PostgreSQL query fails at runtime."""


def sanitize_db_error(exc: Exception) -> str:
    """Strip connection strings and driver wrapper noise from database errors."""
    msg = _DSN_RE.sub("postgresql://***REDACTED***", str(exc))
    first_line = msg.splitlines()[0] if msg else "Database query failed"
    cleaned = re.sub(r"^\([^)]+\)\s*", "", first_line)
    return cleaned[:300]


def _serialize_cell(value: Any) -> Any:
    """Convert PostgreSQL scalar values into JSON-safe primitives."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    return value


class SQLExecutor:
    """Executes validated SQL using the least-privilege ai2bi_reader connection."""

    def __init__(self, settings: Settings, engine: AsyncEngine | None = None) -> None:
        self.settings = settings
        self.engine = engine or create_async_engine(
            settings.analytics_database_url,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=10,
        )

    async def close(self) -> None:
        """Dispose underlying SQLAlchemy async engine."""
        await self.engine.dispose()

    async def execute(self, sql: str) -> ExecutionResult:
        """Run a validated SELECT query in a read-only transaction with statement timeout."""
        start = time.perf_counter()
        timeout_ms = self.settings.sql_statement_timeout_ms
        max_rows = self.settings.sql_max_rows

        try:
            async with self.engine.connect() as conn, conn.begin():
                await conn.execute(text("SET LOCAL TRANSACTION READ ONLY"))
                await conn.execute(text(f"SET LOCAL statement_timeout = {int(timeout_ms)}"))
                result = await conn.execute(text(sql))
                columns = list(result.keys())
                fetched = result.fetchmany(max_rows + 1)
        except Exception as exc:
            raise SQLExecutionError(sanitize_db_error(exc)) from exc

        truncated = len(fetched) > max_rows
        rows = [
            [_serialize_cell(val) for val in row]
            for row in fetched[:max_rows]
        ]
        elapsed_ms = int((time.perf_counter() - start) * 1000)

        return ExecutionResult(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            execution_ms=elapsed_ms,
            truncated=truncated,
        )
