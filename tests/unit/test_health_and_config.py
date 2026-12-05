"""Tests for foundation configuration, logging redaction, and health endpoints."""

from fastapi.testclient import TestClient

from app.api import routes_health
from app.api.schemas import DependencyStatus
from app.config import Settings
from app.main import create_app
from app.observability.logging import redact_sensitive_data


def test_settings_defaults_and_cors_parsing() -> None:
    """Default settings parse CORS origins and safety limits cleanly."""
    settings = Settings(cors_origins="http://localhost:3000, https://example.com ")
    assert settings.cors_origin_list == ["http://localhost:3000", "https://example.com"]
    assert settings.sql_max_rows == 500
    assert settings.sql_statement_timeout_ms == 5000
    assert settings.embedding_provider == "chromadb_default"


def test_redact_sensitive_data_masks_keys_and_urls() -> None:
    """Secret keys and database URL passwords are scrubbed from logs."""
    event = {
        "llm_api_key": "gsk_super_secret",
        "database_url": "postgresql+asyncpg://ai2bi:my_pass@localhost:5432/ai2bi",
        "event": "startup",
    }
    cleaned = redact_sensitive_data(None, "info", event)
    assert cleaned["llm_api_key"] == "***REDACTED***"
    assert cleaned["database_url"] == "postgresql+asyncpg://ai2bi:***REDACTED***@localhost:5432/ai2bi"
    assert cleaned["event"] == "startup"


def test_health_endpoint_returns_ok() -> None:
    """GET /health returns 200 and environment metadata."""
    app = create_app(Settings(app_env="test"))
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "environment": "test"}


def test_ready_endpoint_reports_ready_when_all_probes_pass(monkeypatch) -> None:
    """GET /ready returns 200 when Postgres, Redis, and Chroma probes pass."""

    async def ok_probe(_settings: Settings) -> DependencyStatus:
        return DependencyStatus(ok=True, detail="reachable")

    monkeypatch.setattr(routes_health, "check_postgres", ok_probe)
    monkeypatch.setattr(routes_health, "check_redis", ok_probe)
    monkeypatch.setattr(routes_health, "check_chroma", ok_probe)

    app = create_app(Settings(app_env="test"))
    with TestClient(app) as client:
        response = client.get("/ready")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    assert payload["dependencies"]["postgres"]["ok"] is True


def test_ready_endpoint_returns_503_when_dependency_fails(monkeypatch) -> None:
    """GET /ready returns 503 degraded if any dependency probe fails."""

    async def ok_probe(_settings: Settings) -> DependencyStatus:
        return DependencyStatus(ok=True, detail="reachable")

    async def fail_probe(_settings: Settings) -> DependencyStatus:
        return DependencyStatus(ok=False, detail="connection refused")

    monkeypatch.setattr(routes_health, "check_postgres", ok_probe)
    monkeypatch.setattr(routes_health, "check_redis", fail_probe)
    monkeypatch.setattr(routes_health, "check_chroma", ok_probe)

    app = create_app(Settings(app_env="test"))
    with TestClient(app) as client:
        response = client.get("/ready")

    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["dependencies"]["redis"]["ok"] is False
