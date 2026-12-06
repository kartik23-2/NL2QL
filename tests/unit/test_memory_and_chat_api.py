"""Unit tests for Redis key isolation, query cache, metrics, and chat API."""

from typing import Any
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.config import Settings
from app.container import AppContainer
from app.main import create_app
from app.memory.query_cache import RedisQueryCache, build_query_hash
from app.memory.session_store import (
    InMemorySessionStore,
    RedisSessionStore,
    session_messages_key,
)
from app.observability.metrics import MetricsRegistry
from tests.unit.test_langgraph_workflow import _build_test_graph


class FakeRedis:
    """Minimal async Redis double verifying key isolation and TTL."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key: str) -> str | None:
        return self.data.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self.data[key] = value
        if ex is not None:
            self.ttls[key] = ex
        return True

    async def delete(self, *keys: str) -> int:
        removed = 0
        for key in keys:
            if key in self.data:
                del self.data[key]
                removed += 1
        return removed

    async def aclose(self) -> None:
        return None


async def test_redis_session_isolation_and_ttl() -> None:
    """Sessions are isolated by (user_id, session_id) and enforce TTL."""
    fake_redis = FakeRedis()
    store = RedisSessionStore(fake_redis, ttl_seconds=3600)  # type: ignore[arg-type]

    await store.append_turn("alice", "sess_1", {"user": "Revenue?", "resolved_kpi": "net_revenue"})
    await store.append_turn("bob", "sess_1", {"user": "Orders?", "resolved_kpi": "order_count"})

    alice_ctx = await store.get_context("alice", "sess_1")
    bob_ctx = await store.get_context("bob", "sess_1")

    assert len(alice_ctx) == 1
    assert alice_ctx[0]["resolved_kpi"] == "net_revenue"
    assert len(bob_ctx) == 1
    assert bob_ctx[0]["resolved_kpi"] == "order_count"
    assert fake_redis.ttls[session_messages_key("alice", "sess_1")] == 3600

    await store.clear_session("alice", "sess_1")
    assert await store.get_context("alice", "sess_1") == []
    assert len(await store.get_context("bob", "sess_1")) == 1


async def test_query_cache_hash_and_ttl() -> None:
    """Query cache normalizes question whitespace and respects user isolation."""
    h1 = build_query_hash("alice", "  Show Net   Revenue ")
    h2 = build_query_hash("alice", "show net revenue")
    h3 = build_query_hash("bob", "show net revenue")
    assert h1 == h2
    assert h1 != h3

    fake_redis = FakeRedis()
    cache = RedisQueryCache(fake_redis, ttl_seconds=600)  # type: ignore[arg-type]
    await cache.set("alice", "show net revenue", {"status": "completed", "answer": "ok"})
    hit = await cache.get("alice", "SHOW NET REVENUE")
    miss = await cache.get("bob", "show net revenue")
    assert hit is not None and hit["answer"] == "ok"
    assert miss is None


def test_chat_api_session_and_kpi_endpoints() -> None:
    """POST /api/v1/chat, session endpoints, KPIs, and metrics work end-to-end."""
    settings = Settings(app_env="test")
    graph, _ = _build_test_graph()
    fake_redis = FakeRedis()
    session_store = InMemorySessionStore()
    query_cache = RedisQueryCache(fake_redis, ttl_seconds=300)  # type: ignore[arg-type]

    # Attach session_store to graph by using a fake executor & container
    fake_executor = AsyncMock()
    container = AppContainer(
        settings=settings,
        graph=graph,
        session_store=session_store,
        query_cache=query_cache,
        sql_executor=fake_executor,
        redis_client=fake_redis,  # type: ignore[arg-type]
        metrics=MetricsRegistry(),
    )

    app = create_app(settings=settings, container=container)
    with TestClient(app) as client:
        # 1. KPI catalog endpoint
        kpis_resp = client.get("/api/v1/kpis")
        assert kpis_resp.status_code == 200
        assert kpis_resp.json()["count"] >= 20

        # 2. Chat endpoint (first call populates cache)
        chat_resp = client.post(
            "/api/v1/chat",
            json={
                "session_id": "sess_demo",
                "user_id": "alice",
                "message": "Show net revenue by category",
            },
        )
        assert chat_resp.status_code == 200
        body: dict[str, Any] = chat_resp.json()
        assert body["status"] == "completed"
        assert body["data"]["columns"] == ["category_name", "net_revenue"]
        assert body["chart"]["chart_type"] == "bar"
        assert body["metadata"]["cache_hit"] is False

        # 3. Second identical fresh call hits query cache
        cached_resp = client.post(
            "/api/v1/chat",
            json={
                "session_id": "sess_demo",
                "user_id": "alice",
                "message": "show net revenue by category",
            },
        )
        assert cached_resp.status_code == 200
        assert cached_resp.json()["metadata"]["cache_hit"] is True

        # 4. Clarification endpoint contract
        clarify_resp = client.post(
            "/api/v1/chat",
            json={
                "session_id": "sess_clarify",
                "user_id": "alice",
                "message": "Show revenue last month.",
            },
        )
        assert clarify_resp.status_code == 200
        assert clarify_resp.json()["status"] == "clarification_required"
        assert "Net Revenue" in clarify_resp.json()["options"]

        # 5. Metrics & Session endpoints
        metrics_resp = client.get("/api/v1/metrics")
        assert metrics_resp.status_code == 200
        assert metrics_resp.json()["requests_total"] == 3
        assert metrics_resp.json()["cache_hits_total"] == 1

        del_resp = client.delete("/api/v1/sessions/sess_demo?user_id=alice")
        assert del_resp.status_code == 200
        assert del_resp.json()["status"] == "deleted"


def test_chat_api_returns_structured_error_instead_of_500() -> None:
    """Unhandled graph errors return structured error JSON with CORS instead of 500."""

    class FailingGraph:
        async def ainvoke(self, _payload: dict[str, Any]) -> dict[str, Any]:
            raise RuntimeError("upstream LLM timeout")

    settings = Settings(app_env="test")
    fake_redis = FakeRedis()
    container = AppContainer(
        settings=settings,
        graph=FailingGraph(),
        session_store=InMemorySessionStore(),
        query_cache=None,
        sql_executor=AsyncMock(),
        redis_client=fake_redis,  # type: ignore[arg-type]
        metrics=MetricsRegistry(),
    )
    app = create_app(settings=settings, container=container)
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/chat",
            headers={"Origin": "http://localhost:3000"},
            json={"session_id": "s_err", "user_id": "alice", "message": "Show revenue"},
        )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert resp.json()["status"] == "error"
    assert "RuntimeError" in resp.json()["answer"]
