"""Runtime dependency container wiring AI2BI services together."""

from dataclasses import dataclass
from typing import Any

import redis.asyncio as aioredis

from app.agents.coding_agent import CodingAgent, RepairAgent
from app.agents.formatter import ResultFormatterAgent
from app.agents.kpi_clarifier import KPIClarifierAgent
from app.agents.supervisor import SupervisorAgent
from app.config import Settings
from app.graph.builder import build_ai2bi_graph
from app.graph.nodes import GraphDependencies
from app.llm.factory import build_llm_provider
from app.memory.query_cache import RedisQueryCache
from app.memory.redis_client import build_redis_client
from app.memory.session_store import RedisSessionStore
from app.observability.metrics import MetricsRegistry
from app.retrieval.kpi_retriever import KPIRetriever
from app.retrieval.schema_retriever import SchemaRetriever
from app.sql.executor import SQLExecutor
from app.sql.generator import SQLGenerator


@dataclass
class AppContainer:
    """Holds initialized AI2BI services for request handlers and shutdown."""

    settings: Settings
    graph: Any
    session_store: Any
    query_cache: Any
    sql_executor: SQLExecutor
    redis_client: aioredis.Redis
    metrics: MetricsRegistry

    async def close(self) -> None:
        """Cleanly dispose database and Redis connections."""
        await self.sql_executor.close()
        await self.redis_client.aclose()


def build_app_container(settings: Settings) -> AppContainer:
    """Construct the full AI2BI runtime graph and infrastructure clients."""
    llm = build_llm_provider(settings)
    kpi_retriever = KPIRetriever(settings)
    schema_retriever = SchemaRetriever(settings)
    generator = SQLGenerator(llm)
    sql_executor = SQLExecutor(settings)
    redis_client = build_redis_client(settings)

    session_store = RedisSessionStore(
        redis_client=redis_client,
        ttl_seconds=settings.session_ttl_seconds,
    )
    query_cache = RedisQueryCache(
        redis_client=redis_client,
        ttl_seconds=settings.query_cache_ttl_seconds,
    )

    deps = GraphDependencies(
        settings=settings,
        supervisor=SupervisorAgent(llm),
        kpi_clarifier=KPIClarifierAgent(llm, kpi_retriever),
        schema_retriever=schema_retriever,
        coding_agent=CodingAgent(generator),
        repair_agent=RepairAgent(generator),
        sql_executor=sql_executor,
        formatter=ResultFormatterAgent(llm, use_llm=settings.formatter_use_llm),
        session_store=session_store,
    )
    graph = build_ai2bi_graph(deps)

    return AppContainer(
        settings=settings,
        graph=graph,
        session_store=session_store,
        query_cache=query_cache,
        sql_executor=sql_executor,
        redis_client=redis_client,
        metrics=MetricsRegistry(),
    )
