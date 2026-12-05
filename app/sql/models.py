"""Pydantic models for NL2SQL generation, validation, and execution."""

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field


class SQLGeneration(BaseModel):
    """Structured output returned by the SQL Coding/Repair agent."""

    sql: str = Field(min_length=1)
    tables_used: list[str] = Field(default_factory=list)
    columns_used: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    explanation: str = Field(default="")


@dataclass(frozen=True)
class ValidatedSQL:
    """Result of AST validation and row-limit normalization."""

    sql: str
    tables_used: list[str]


class ExecutionResult(BaseModel):
    """Normalized read-only query execution output."""

    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    row_count: int = 0
    execution_ms: int = 0
    truncated: bool = False
