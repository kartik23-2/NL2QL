"""Unit tests for schema RAG, deterministic join graph, and KPI retrieval."""

import hashlib

import chromadb
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings

from app.config import Settings
from app.retrieval.join_graph import resolve_join_paths
from app.retrieval.kpi_retriever import KPIRetriever
from app.retrieval.schema_indexer import index_all_collections
from app.retrieval.schema_loader import (
    build_kpi_documents,
    build_schema_documents,
    load_kpis,
    load_schema_catalog,
)
from app.retrieval.schema_retriever import SchemaRetriever


class DeterministicHashEmbedding(EmbeddingFunction[Documents]):
    """Offline deterministic 16-d bag-of-words embedding for ChromaDB unit tests."""

    def __init__(self) -> None:
        pass

    @staticmethod
    def name() -> str:
        return "deterministic_hash_test"

    def get_config(self) -> dict[str, object]:
        return {"name": self.name()}

    @classmethod
    def build_from_config(cls, config: dict[str, object]) -> "DeterministicHashEmbedding":
        return cls()

    def __call__(self, input: Documents) -> Embeddings:
        vectors: Embeddings = []
        for doc in input:
            vec = [0.0] * 16
            for token in doc.lower().split():
                digest = hashlib.sha256(token.encode("utf-8")).digest()
                idx = digest[0] % 16
                vec[idx] += 1.0
            norm = sum(v * v for v in vec) ** 0.5 or 1.0
            vectors.append([v / norm for v in vec])
        return vectors


def test_join_graph_resolves_multi_hop_path() -> None:
    """BFS finds intermediate tables linking orders and categories."""
    tables, edges = resolve_join_paths(["orders", "categories"])
    assert set(tables) == {"orders", "order_items", "products", "categories"}
    conditions = {edge.condition for edge in edges}
    assert "orders.order_id = order_items.order_id" in conditions
    assert "order_items.product_id = products.product_id" in conditions
    assert "products.category_id = categories.category_id" in conditions


def test_schema_and_kpi_document_builders() -> None:
    """Document builders produce table, column, join, and KPI documents."""
    catalog = load_schema_catalog()
    kpis = load_kpis()
    schema_docs = build_schema_documents(catalog)
    kpi_docs = build_kpi_documents(kpis)

    doc_types = {doc.metadata["type"] for doc in schema_docs}
    assert doc_types == {"table", "column", "join"}
    assert len(kpi_docs) == len(kpis)


def test_chroma_indexing_and_retrieval_end_to_end() -> None:
    """Indexing into Ephemeral ChromaDB retrieves required tables, joins, and KPIs."""
    settings = Settings(app_env="test")
    client = chromadb.EphemeralClient()
    embedder = DeterministicHashEmbedding()

    counts = index_all_collections(settings, client=client, embedding_fn=embedder)
    assert counts["schema_documents"] > 50
    assert counts["kpi_documents"] >= 20

    kpi_retriever = KPIRetriever(settings, client=client, embedding_fn=embedder)
    revenue_kpis = kpi_retriever.retrieve("Show revenue last month")
    revenue_names = {kpi.name for kpi in revenue_kpis}
    assert {"gross_revenue", "net_revenue"} <= revenue_names

    net_rev = next(k for k in revenue_kpis if k.name == "net_revenue")
    schema_retriever = SchemaRetriever(settings, client=client, embedding_fn=embedder)
    ctx = schema_retriever.retrieve(
        "Compare net revenue by category and region",
        selected_kpis=[net_rev],
    )
    assert ctx.retrieval_source == "chromadb"
    assert {"orders", "order_items", "returns"} <= set(ctx.allowed_tables)
    assert len(ctx.join_edges) >= 2
    assert "APPROVED JOIN PATHS" in ctx.format_for_prompt()


def test_schema_retriever_lexical_fallback_when_chroma_missing() -> None:
    """SchemaRetriever falls back cleanly when ChromaDB collection does not exist."""
    settings = Settings(app_env="test", chroma_collection_schema="missing_collection")
    client = chromadb.EphemeralClient()
    retriever = SchemaRetriever(settings, client=client, embedding_fn=DeterministicHashEmbedding())
    ctx = retriever.retrieve("What is inventory stock on hand by product?")
    assert ctx.retrieval_source == "lexical_fallback"
    assert "inventory_snapshots" in ctx.allowed_tables
