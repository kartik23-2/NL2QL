"""Security regression tests blocking SQL mutations, injections, and catalog access."""

import pytest

from app.sql.policies import UnsafeSQL
from app.sql.validator import validate_sql

ALLOWED = {"orders", "order_items", "customers", "products", "categories"}


@pytest.mark.parametrize(
    "malicious_sql",
    [
        "DELETE FROM orders",
        "UPDATE orders SET status = 'cancelled'",
        "INSERT INTO orders (order_id) VALUES (999999)",
        "DROP TABLE orders",
        "ALTER TABLE orders ADD COLUMN hacked TEXT",
        "CREATE TABLE evil (id INT)",
        "GRANT ALL ON orders TO public",
        "COPY orders TO '/tmp/orders.csv'",
        "SELECT 1; DROP TABLE orders;",
        "SELECT * INTO evil_copy FROM orders",
        "SELECT * FROM orders FOR UPDATE",
        "SELECT pg_sleep(10) FROM orders",
        "SELECT pg_read_file('/etc/passwd') FROM orders",
        "SELECT * FROM pg_catalog.pg_shadow",
        "SELECT * FROM information_schema.tables",
        "SELECT * FROM public.users",
    ],
)
def test_unsafe_sql_patterns_are_blocked(malicious_sql: str) -> None:
    """All mutation, DDL, multi-statement, catalog, and dangerous function queries fail."""
    with pytest.raises(UnsafeSQL):
        validate_sql(malicious_sql, ALLOWED)
