"""End-to-end FastAPI + LangGraph + SessionStore + ChromaDB integration tests."""

from unittest.mock import AsyncMock

import chromadb
from fastapi.testclient import TestClient

from app.agents.coding_agent import CodingAgent, RepairAgent
from app.agents.formatter import ResultFormatterAgent
from app.agents.kpi_clarifier import KPIClarifierAgent
from app.agents.supervisor import SupervisorAgent, SupervisorDecision
from app.config import Settings
from app.container import AppContainer
from app.graph.builder import build_ai2bi_graph
from app.graph.nodes import GraphDependencies
from app.main import create_app
from app.memory.query_cache import RedisQueryCache
from app.memory.session_store import InMemorySessionStore
from app.observability.metrics import MetricsRegistry
from app.retrieval.kpi_retriever import KPIRetriever
from app.retrieval.schema_indexer import index_all_collections
from app.retrieval.schema_retriever import SchemaRetriever
from app.sql.generator import SQLGenerator
from tests.unit.test_langgraph_workflow import FakeExecutor, ScriptedLLM
from tests.unit.test_memory_and_chat_api import FakeRedis
from tests.unit.test_retrieval import DeterministicHashEmbedding


def test_multi_turn_clarification_and_followup_flow() -> None:
    """Verify full FastAPI flow: ambiguous -> clarified -> completed -> follow-up session."""
    settings = Settings(app_env="test", sql_max_repair_attempts=2)
    chroma_client = chromadb.EphemeralClient()
    embedder = DeterministicHashEmbedding()
    index_all_collections(settings, client=chroma_client, embedding_fn=embedder)

    sql_cat = (
        "SELECT c.category_name, SUM(oi.quantity * oi.unit_price - oi.discount_amount) "
        "- COALESCE(SUM(r.refund_amount), 0) AS net_revenue "
        "FROM orders o JOIN order_items oi ON o.order_id = oi.order_id "
        "JOIN products p ON oi.product_id = p.product_id "
        "JOIN categories c ON p.category_id = c.category_id "
        "LEFT JOIN returns r ON oi.order_item_id = r.order_item_id "
        "GROUP BY c.category_name"
    )
    sql_india = (
        "SELECT c.category_name, SUM(oi.quantity * oi.unit_price - oi.discount_amount) "
        "- COALESCE(SUM(r.refund_amount), 0) AS net_revenue "
        "FROM orders o JOIN customers cu ON o.customer_id = cu.customer_id "
        "JOIN regions rg ON cu.region_id = rg.region_id "
        "JOIN order_items oi ON o.order_id = oi.order_id "
        "JOIN products p ON oi.product_id = p.product_id "
        "JOIN categories c ON p.category_id = c.category_id "
        "LEFT JOIN returns r ON oi.order_item_id = r.order_item_id "
        "WHERE rg.country = 'India' GROUP BY c.category_name"
    )

    class ContextAwareScriptedLLM(ScriptedLLM):
        async def structured_generate(self, system_prompt: str, user_prompt: str, output_schema):
            if output_schema is SupervisorDecision:
                current = user_prompt.split("CURRENT USER QUESTION:\n")[-1].strip()
                if current == "Now only India" and "Net revenue by category" in user_prompt:
                    return SupervisorDecision(
                        intent="analytics",
                        rewritten_question="Net revenue by category for India",
                        requires_context=True,
                    )
            return await super().structured_generate(system_prompt, user_prompt, output_schema)

    llm = ContextAwareScriptedLLM(sql_sequence=[sql_cat, sql_india])
    session_store = InMemorySessionStore()
    fake_redis = FakeRedis()
    query_cache = RedisQueryCache(fake_redis, ttl_seconds=300)  # type: ignore[arg-type]
    executor = FakeExecutor()

    deps = GraphDependencies(
        settings=settings,
        supervisor=SupervisorAgent(llm),
        kpi_clarifier=KPIClarifierAgent(
            llm, KPIRetriever(settings, client=chroma_client, embedding_fn=embedder)
        ),
        schema_retriever=SchemaRetriever(settings, client=chroma_client, embedding_fn=embedder),
        coding_agent=CodingAgent(SQLGenerator(llm)),
        repair_agent=RepairAgent(SQLGenerator(llm)),
        sql_executor=executor,  # type: ignore[arg-type]
        formatter=ResultFormatterAgent(llm),
        session_store=session_store,
    )
    graph = build_ai2bi_graph(deps)

    container = AppContainer(
        settings=settings,
        graph=graph,
        session_store=session_store,
        query_cache=query_cache,
        sql_executor=AsyncMock(),
        redis_client=fake_redis,  # type: ignore[arg-type]
        metrics=MetricsRegistry(),
    )

    app = create_app(settings=settings, container=container)
    with TestClient(app) as client:
        # Turn 1: Ambiguous bare "revenue"
        r1 = client.post(
            "/api/v1/chat",
            json={"session_id": "s_multi", "user_id": "u_test", "message": "Show revenue."},
        )
        assert r1.status_code == 200
        assert r1.json()["status"] == "clarification_required"

        # Turn 2: Explicit net revenue by category
        r2 = client.post(
            "/api/v1/chat",
            json={
                "session_id": "s_multi",
                "user_id": "u_test",
                "message": "Net revenue by category",
            },
        )
        assert r2.status_code == 200
        assert r2.json()["status"] == "completed"

        # Turn 3: Follow-up in same session (context exists, skips cold cache)
        r3 = client.post(
            "/api/v1/chat",
            json={
                "session_id": "s_multi",
                "user_id": "u_test",
                "message": "Now only India",
            },
        )
        assert r3.status_code == 200
        assert r3.json()["status"] == "completed"

        sess = client.get("/api/v1/sessions/s_multi?user_id=u_test")
        assert sess.status_code == 200
        assert len(sess.json()["turns"]) == 3
