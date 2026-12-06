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


def _format_num(value: Any) -> str:
    if isinstance(value, float):
        if abs(value) >= 1_000_000:
            return f"{value / 1_000_000:,.2f}M"
        return f"{value:,.2f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def _deterministic_summary(
    columns: list[str],
    rows: list[list[Any]],
    chart: ChartSpec,
) -> str:
    """Build a fast, zero-hallucination data summary directly from query rows."""
    if len(rows) == 1:
        pairs = ", ".join(
            f"{col}: {_format_num(val)}" for col, val in zip(columns, rows[0], strict=False)
        )
        return f"Result: {pairs}."

    if chart.chart_type == "line" and chart.x_column and chart.y_columns:
        x_idx = columns.index(chart.x_column)
        y_col = chart.y_columns[0]
        y_idx = columns.index(y_col)
        first_x, first_y = rows[0][x_idx], rows[0][y_idx]
        last_x, last_y = rows[-1][x_idx], rows[-1][y_idx]
        if isinstance(first_y, (int, float)) and isinstance(last_y, (int, float)) and first_y != 0:
            pct = ((last_y - first_y) / abs(first_y)) * 100.0
            direction = "increased" if pct >= 0 else "decreased"
            return (
                f"Returned {len(rows)} periods ({first_x} to {last_x}); "
                f"{y_col} {direction} by {abs(pct):.1f}% "
                f"from {_format_num(first_y)} to {_format_num(last_y)}."
            )

    if chart.x_column and chart.y_columns:
        x_idx = columns.index(chart.x_column)
        y_col = chart.y_columns[0]
        y_idx = columns.index(y_col)
        ranked = sorted(
            [r for r in rows if isinstance(r[y_idx], (int, float))],
            key=lambda r: float(r[y_idx]),
            reverse=True,
        )
        if len(ranked) >= 2:
            top_x, top_y = ranked[0][x_idx], ranked[0][y_idx]
            sec_x, sec_y = ranked[1][x_idx], ranked[1][y_idx]
            return (
                f"Returned {len(rows)} rows; {top_x} led {y_col} at {_format_num(top_y)}, "
                f"followed by {sec_x} at {_format_num(sec_y)}."
            )

    return f"Query returned {len(rows)} row(s) across {', '.join(columns)}."


class ResultFormatterAgent:
    """Formats query results into natural language insights and ChartSpec."""

    def __init__(self, llm: LLMProvider, use_llm: bool = False) -> None:
        self.llm = llm
        self.use_llm = use_llm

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

        if not self.use_llm:
            return _deterministic_summary(columns, rows, chart), chart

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
            return _deterministic_summary(columns, rows, chart), chart
