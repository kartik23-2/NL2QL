"""Unit tests for SQLGlot AST validator and SQL error sanitization."""

from datetime import date
from decimal import Decimal

import pytest

from app.sql.executor import _serialize_cell, sanitize_db_error
from app.sql.policies import SQLPolicyConfig, UnsafeSQL
from app.sql.validator import validate_sql


def test_valid_select_with_cte_and_joins_injects_limit() -> None:
    """Valid analytics SELECT with CTE passes and gets LIMIT injected."""
    sql = """
    WITH monthly AS (
        SELECT DATE_TRUNC('month', o.order_date) AS m, SUM(oi.quantity * oi.unit_price) AS rev
        FROM analytics.orders o
        JOIN analytics.order_items oi ON o.order_id = oi.order_id
        GROUP BY 1
    )
    SELECT m, rev FROM monthly ORDER BY m
    """
    res = validate_sql(sql, {"orders", "order_items"})
    assert set(res.tables_used) == {"orders", "order_items"}
    assert "LIMIT 500" in res.sql.upper()


def test_limit_above_policy_max_is_clamped() -> None:
    """Requested LIMIT above policy max_rows is clamped to max_rows."""
    res = validate_sql(
        "SELECT order_id FROM orders LIMIT 5000",
        {"orders"},
        SQLPolicyConfig(max_rows=500),
    )
    assert "LIMIT 500" in res.sql.upper()
    assert "5000" not in res.sql


def test_smaller_limit_is_preserved() -> None:
    """Requested LIMIT <= max_rows is preserved."""
    res = validate_sql("SELECT order_id FROM orders LIMIT 10", {"orders"})
    assert "LIMIT 10" in res.sql.upper()


def test_unknown_table_is_rejected() -> None:
    """Unapproved tables raise UnsafeSQL."""
    with pytest.raises(UnsafeSQL, match="Unapproved table"):
        validate_sql("SELECT * FROM secret_users", {"orders", "customers"})


def test_sanitize_db_error_masks_credentials() -> None:
    """Database error sanitizer strips DSN passwords and truncates safely."""
    exc = RuntimeError(
        "connection failed for postgresql+asyncpg://ai2bi_reader:secret123@db:5432/ai2bi\nDETAIL"
    )
    cleaned = sanitize_db_error(exc)
    assert "secret123" not in cleaned
    assert "***REDACTED***" in cleaned
    assert _serialize_cell(Decimal("12.50")) == 12.5
    assert _serialize_cell(date(2026, 12, 1)) == "2026-12-01"
