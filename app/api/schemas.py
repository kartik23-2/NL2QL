"""Pydantic schemas for AI2BI HTTP contracts."""

from typing import Any, Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Liveness probe response."""

    status: Literal["ok"] = "ok"
    environment: str


class DependencyStatus(BaseModel):
    """Health check result for an external dependency."""

    ok: bool
    detail: str


class ReadinessResponse(BaseModel):
    """Readiness probe response aggregating dependencies."""

    status: Literal["ready", "degraded"]
    dependencies: dict[str, DependencyStatus]


class ChartSpec(BaseModel):
    """Constrained frontend chart specification."""

    chart_type: Literal["bar", "line", "area", "pie", "none"] = "none"
    x_column: str | None = None
    y_columns: list[str] = Field(default_factory=list)
    title: str | None = None


class ChatRequest(BaseModel):
    """Incoming conversational BI request."""

    session_id: str = Field(min_length=1, max_length=128)
    user_id: str = Field(default="demo_user", min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=2000)


class TabularData(BaseModel):
    """Tabular query result."""

    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)


class ChatResponse(BaseModel):
    """Conversational BI response."""

    request_id: str
    session_id: str
    status: Literal["completed", "clarification_required", "rejected", "error"]
    answer: str
    question: str | None = None
    options: list[str] = Field(default_factory=list)
    sql: str | None = None
    data: TabularData = Field(default_factory=TabularData)
    chart: ChartSpec = Field(default_factory=ChartSpec)
    metadata: dict[str, Any] = Field(default_factory=dict)
