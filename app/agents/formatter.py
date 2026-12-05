"""Result formatter producing concise insights and constrained chart specs."""

from typing import Any, Literal

from pydantic import BaseModel

from app.api.schemas import ChartSpec
from app.llm.base import LLMProvider, LLMProviderError

FORMATTER_SYSTEM_PROMPT = """You summarize SQL query results into concise business insights.
Never invent numbers that are not present in the provided rows.
Keep the explanation under 3 sentences."""


class InsightSummary(BaseModel):
    """Structured narrative explanation of query output."""

    answer: str


def infer_chart_spec(columns: list[str], rows: list[list[Any]]) -> ChartSpec:
    """Deterministically infer a safe frontend ChartSpec from tabular results."""
    if len(columns) < 2 or len(rows) <= 1:
        return ChartSpec(chart_type="none")

    x_col = columns[0]
    y_cols: list[str] = []
    for idx, col_name in enumerate(columns[1:], start=1):
        sample_vals = [row[idx] for row in rows[:10] if idx < len(row) and row[idx] is not None]
        if sample_vals and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) for v in sample_vals
        ):
            y_cols.append(col_name)

    if not y_cols:
        return ChartSpec(chart_type="none")

    x_lower = x_col.lower()
    chart_type: Literal["bar", "line", "area", "pie", "none"]
    if any(token in x_lower for token in ("date", "month", "week", "day", "quarter", "year")):
        chart_type = "line"
    elif len(rows) <= 6 and len(y_cols) == 1 and "share" in y_cols[0].lower():
        chart_type = "pie"
    else:
        chart_type = "bar"

    return ChartSpec(
        chart_type=chart_type,
        x_column=x_col,
        y_columns=y_cols,
        title=f"{', '.join(y_cols)} by {x_col}",
    )


class ResultFormatterAgent:
    """Formats query results into natural language insights and ChartSpec."""

    def __init__(self, llm: LLMProvider) -> None:
        self.llm = llm

    async def format_success(
        self,
        question: str,
        columns: list[str],
        rows: list[list[Any]],
        sql_explanation: str = "",
    ) -> tuple[str, ChartSpec]:
        """Generate narrative summary and ChartSpec for executed query results."""
        chart = infer_chart_spec(columns, rows)
        if not rows:
            return "No matching records were found for your filters.", chart

        preview_rows = rows[:15]
        prompt = (
            f"QUESTION: {question}\n"
            f"COLUMNS: {columns}\n"
            f"TOP ROWS ({len(rows)} total): {preview_rows}\n"
            f"SQL NOTE: {sql_explanation}"
        )
        try:
            summary = await self.llm.structured_generate(
                system_prompt=FORMATTER_SYSTEM_PROMPT,
                user_prompt=prompt,
                output_schema=InsightSummary,
            )
            return summary.answer, chart
        except LLMProviderError:
            return f"Query returned {len(rows)} row(s) across columns {', '.join(columns)}.", chart
