"""Index schema, column, join, and KPI documents into ChromaDB."""

from typing import Any

from chromadb.api import ClientAPI

from app.config import Settings
from app.retrieval.chroma_client import build_chroma_client, build_embedding_function
from app.retrieval.schema_loader import (
    IndexableDocument,
    build_kpi_documents,
    build_schema_documents,
    load_kpis,
    load_schema_catalog,
)


def _upsert_documents(
    client: ClientAPI,
    collection_name: str,
    embedding_fn: Any,
    docs: list[IndexableDocument],
) -> int:
    """Upsert normalized documents into a Chroma collection."""
    collection = client.get_or_create_collection(
        name=collection_name,
        embedding_function=embedding_fn,
    )
    collection.upsert(
        ids=[doc.doc_id for doc in docs],
        documents=[doc.text for doc in docs],
        metadatas=[doc.metadata for doc in docs],  # type: ignore[arg-type]
    )
    return len(docs)


def index_all_collections(
    settings: Settings,
    client: ClientAPI | None = None,
    embedding_fn: Any | None = None,
) -> dict[str, int]:
    """Index RetailPulse schema docs and KPI glossary into ChromaDB."""
    resolved_client = client or build_chroma_client(settings)
    resolved_embedder = embedding_fn or build_embedding_function(settings)

    catalog = load_schema_catalog()
    kpis = load_kpis()

    schema_docs = build_schema_documents(catalog)
    kpi_docs = build_kpi_documents(kpis)

    schema_count = _upsert_documents(
        resolved_client,
        settings.chroma_collection_schema,
        resolved_embedder,
        schema_docs,
    )
    kpi_count = _upsert_documents(
        resolved_client,
        settings.chroma_collection_kpi,
        resolved_embedder,
        kpi_docs,
    )
    return {"schema_documents": schema_count, "kpi_documents": kpi_count}
