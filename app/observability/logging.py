"""Structured logging configuration with secret redaction."""

import logging
import re
from collections.abc import Mapping, MutableMapping
from typing import Any

import structlog

_SENSITIVE_KEYS = {
    "api_key",
    "llm_api_key",
    "openai_api_key",
    "password",
    "authorization",
    "token",
    "secret",
}
_URL_CRED_PATTERN = re.compile(r"(://[^:\s/]+:)([^@\s]+)(@)")


def redact_sensitive_data(
    _logger: Any,
    _method_name: str,
    event_dict: MutableMapping[str, Any],
) -> Mapping[str, Any]:
    """Scrub credentials and secret keys before emitting logs."""
    sanitized: dict[str, Any] = {}
    for key, value in event_dict.items():
        if key.lower() in _SENSITIVE_KEYS:
            sanitized[key] = "***REDACTED***"
        elif isinstance(value, str):
            sanitized[key] = _URL_CRED_PATTERN.sub(r"\1***REDACTED***\3", value)
        else:
            sanitized[key] = value
    return sanitized


def configure_logging(log_level: str = "INFO") -> None:
    """Configure structlog JSON logging."""
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)
    logging.basicConfig(level=numeric_level, format="%(message)s")

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            redact_sensitive_data,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a structured logger bound with module name."""
    return structlog.get_logger(name)  # type: ignore[no-any-return]
