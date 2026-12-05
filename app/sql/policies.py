"""SQL security policies and AST allowlist/blocklist constants."""

from dataclasses import dataclass

from sqlglot import exp


class UnsafeSQL(ValueError):
    """Raised when generated SQL violates AI2BI safety policies."""


@dataclass(frozen=True)
class SQLPolicyConfig:
    """Configurable safety bounds for generated SQL."""

    max_length: int = 10_000
    max_rows: int = 500
    statement_timeout_ms: int = 5_000
    allowed_schema: str = "analytics"


DISALLOWED_EXPRESSIONS: tuple[type[exp.Expression], ...] = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.Merge,
    exp.Command,
    exp.Copy,
    exp.Grant,
    exp.Revoke,
    exp.Transaction,
    exp.Commit,
    exp.Rollback,
    exp.Into,
    exp.Lock,
)

BLOCKED_FUNCTIONS: frozenset[str] = frozenset(
    {
        "pg_sleep",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_stat_file",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "lo_import",
        "lo_export",
        "dblink",
        "dblink_exec",
        "current_setting",
        "set_config",
        "inet_server_addr",
        "inet_client_addr",
    }
)

BLOCKED_SCHEMAS: frozenset[str] = frozenset(
    {
        "pg_catalog",
        "information_schema",
        "pg_toast",
        "pg_temp",
    }
)
