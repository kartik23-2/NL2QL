"""SQLGlot AST validator enforcing read-only PostgreSQL SELECT policies."""

from sqlglot import exp, parse
from sqlglot.errors import ParseError

from app.sql.models import ValidatedSQL
from app.sql.policies import (
    BLOCKED_FUNCTIONS,
    BLOCKED_SCHEMAS,
    DISALLOWED_EXPRESSIONS,
    SQLPolicyConfig,
    UnsafeSQL,
)


def _extract_cte_names(tree: exp.Expression) -> set[str]:
    """Collect CTE names defined in WITH clauses so they are not flagged as unknown tables."""
    return {
        cte.alias_or_name.lower()
        for cte in tree.find_all(exp.CTE)
        if cte.alias_or_name
    }


def _check_functions(tree: exp.Expression) -> None:
    """Reject dangerous server-side or sleep PostgreSQL functions."""
    for node in tree.walk():
        if isinstance(node, exp.Anonymous):
            fn_name = str(node.name).lower()
        elif isinstance(node, exp.Func):
            fn_name = str(node.sql_name()).lower()
        else:
            continue
        if fn_name in BLOCKED_FUNCTIONS:
            raise UnsafeSQL(f"Blocked SQL function: {fn_name}")


def _check_tables(
    tree: exp.Expression,
    allowed_tables: set[str],
    cte_names: set[str],
    allowed_schema: str,
) -> list[str]:
    """Ensure every referenced table is in the allowlist and not a system catalog."""
    allowed_lower = {name.lower() for name in allowed_tables}
    used_tables: list[str] = []

    for table in tree.find_all(exp.Table):
        schema_name = (table.db or "").lower()
        table_name = (table.name or "").lower()

        if schema_name in BLOCKED_SCHEMAS:
            raise UnsafeSQL(f"Catalog introspection is not allowed: {schema_name}.{table_name}")

        if schema_name and schema_name != allowed_schema.lower():
            raise UnsafeSQL(f"Unapproved schema '{schema_name}' for table '{table_name}'")

        if not schema_name and table_name in cte_names:
            continue

        if table_name not in allowed_lower:
            raise UnsafeSQL(f"Unapproved table: {table_name}")

        if table_name not in used_tables:
            used_tables.append(table_name)

    return used_tables


def _enforce_row_limit(tree: exp.Select | exp.Union, max_rows: int) -> None:
    """Inject or clamp outer LIMIT to max_rows."""
    limit_expr = tree.args.get("limit")
    if limit_expr is None:
        tree.set("limit", exp.Limit(expression=exp.Literal.number(max_rows)))
        return

    if isinstance(limit_expr, exp.Limit) and isinstance(limit_expr.expression, exp.Literal):
        try:
            requested = int(str(limit_expr.expression.this))
            if requested > max_rows or requested <= 0:
                limit_expr.set("expression", exp.Literal.number(max_rows))
        except ValueError:
            limit_expr.set("expression", exp.Literal.number(max_rows))
    else:
        tree.set("limit", exp.Limit(expression=exp.Literal.number(max_rows)))


def validate_sql(
    sql: str,
    allowed_tables: set[str],
    policy: SQLPolicyConfig | None = None,
) -> ValidatedSQL:
    """Parse, validate, and normalize a single PostgreSQL SELECT statement."""
    cfg = policy or SQLPolicyConfig()
    cleaned = sql.strip()
    if not cleaned:
        raise UnsafeSQL("Empty SQL query is not allowed")

    if len(cleaned) > cfg.max_length:
        raise UnsafeSQL(f"SQL exceeds maximum allowed length of {cfg.max_length} characters")

    try:
        statements = [stmt for stmt in parse(cleaned, read="postgres") if stmt is not None]
    except ParseError as exc:
        raise UnsafeSQL(f"SQL syntax parse error: {exc}") from exc

    if len(statements) != 1:
        raise UnsafeSQL("Exactly one SQL statement is allowed")

    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union)):
        raise UnsafeSQL("Only SELECT queries are allowed")

    for node in tree.walk():
        if isinstance(node, DISALLOWED_EXPRESSIONS):
            raise UnsafeSQL(f"Disallowed SQL operation detected: {type(node).__name__}")

    if tree.args.get("locks"):
        raise UnsafeSQL("Row locking clauses (FOR UPDATE / FOR SHARE) are not allowed")

    _check_functions(tree)
    cte_names = _extract_cte_names(tree)
    used_tables = _check_tables(tree, allowed_tables, cte_names, cfg.allowed_schema)
    _enforce_row_limit(tree, cfg.max_rows)

    normalized_sql = tree.sql(dialect="postgres")
    return ValidatedSQL(sql=normalized_sql, tables_used=used_tables)
