"""Schema RAG retriever combining ChromaDB vector search and deterministic join paths."""

import re
from dataclasses import dataclass
from typing import Any

from chromadb.api import ClientAPI

from app.config import Settings
from app.observability.logging import get_logger
from app.retrieval.chroma_client import build_chroma_client, build_embedding_function
from app.retrieval.join_graph import JoinEdge, resolve_join_paths
from app.retrieval.schema_loader import (
    KPIDefinition,
    SchemaCatalog,
    TableDoc,
    format_table_prompt_block,
    load_schema_catalog,
)

logger = get_logger(__name__)
_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def _tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


@dataclass(frozen=True)
class RetrievedSchemaContext:
    """Retrieved schema subset and deterministic join instructions for SQL generation."""

    tables: list[TableDoc]
    allowed_tables: list[str]
    join_edges: list[JoinEdge]
    column_hints: list[str]
    retrieval_source: str

    def format_for_prompt(self) -> str:
        """Render tables, columns, and approved joins for the SQL Coding Agent."""
        table_blocks = "\n\n".join(format_table_prompt_block(table) for table in self.tables)
        joins_text = (
            "\n".join(f"- {edge.condition} ({edge.cardinality})" for edge in self.join_edges)
            or "No joins required (single table)."
        )
        return (
            f"APPROVED TABLES (schema: analytics):\n{table_blocks}\n\n"
            f"APPROVED JOIN PATHS:\n{joins_text}"
        )


class SchemaRetriever:
    """Retrieves relevant tables, columns, and deterministic join paths."""

    def __init__(
        self,
        settings: Settings,
        client: ClientAPI | None = None,
        embedding_fn: Any | None = None,
        catalog: SchemaCatalog | None = None,
    ) -> None:
        self.settings = settings
        self._client = client
        self._embedding_fn = embedding_fn
        self._collection: Any | None = None
        self.catalog = catalog or load_schema_catalog()
        self._table_map: dict[str, TableDoc] = {t.name: t for t in self.catalog.tables}

    def _get_collection(self) -> Any | None:
        if self._collection is not None:
            return self._collection
        try:
            if self._client is None:
                self._client = build_chroma_client(self.settings)
            if self._embedding_fn is None:
                self._embedding_fn = build_embedding_function(self.settings)
            self._collection = self._client.get_collection(
                name=self.settings.chroma_collection_schema,
                embedding_function=self._embedding_fn,
            )
            return self._collection
        except Exception as exc:
            logger.warning("schema_chroma_unavailable_using_lexical_fallback", error=str(exc))
            return None

    def _lexical_rank_tables(
        self,
        query_text: str,
        top_k: int,
        exclude: set[str] | None = None,
    ) -> list[str]:
        q_tokens = _tokenize(query_text)
        excluded = exclude or set()
        scored: list[tuple[int, str]] = []
        for table in self.catalog.tables:
            if table.name in excluded:
                continue
            name_terms = _tokenize(" ".join([table.name, *table.business_terms]))
            col_desc = _tokenize(
                " ".join(
                    [
                        table.domain,
                        table.description,
                        *(col.name for col in table.columns),
                        *(col.description for col in table.columns),
                    ]
                )
            )
            score = 3 * len(q_tokens & name_terms) + len(q_tokens & col_desc)
            if score > 0:
                scored.append((score, table.name))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [name for _, name in scored[:top_k]]

    def retrieve(
        self,
        question: str,
        selected_kpis: list[KPIDefinition] | None = None,
        top_tables: int = 5,
        top_columns: int = 8,
    ) -> RetrievedSchemaContext:
        """Retrieve relevant schema context and compute deterministic join paths."""
        selected_kpis = selected_kpis or []
        kpi_terms = " ".join(
            f"{kpi.name} {' '.join(kpi.synonyms)} {' '.join(kpi.required_tables)}"
            for kpi in selected_kpis
        )
        enriched_query = f"{question} {kpi_terms}".strip()

        retrieved_table_names: list[str] = []
        for kpi in selected_kpis:
            for req_table in kpi.required_tables:
                if req_table in self._table_map and req_table not in retrieved_table_names:
                    retrieved_table_names.append(req_table)

        for t_name in self._lexical_rank_tables(
            enriched_query,
            top_k=3,
            exclude=set(retrieved_table_names),
        ):
            if t_name not in retrieved_table_names:
                retrieved_table_names.append(t_name)

        column_hints: list[str] = []
        retrieval_source = "lexical_fallback"

        collection = self._get_collection()
        if collection is not None:
            try:
                table_res = collection.query(
                    query_texts=[enriched_query],
                    n_results=top_tables,
                    where={"type": "table"},
                )
                for meta in (table_res.get("metadatas") or [[]])[0]:
                    t_name = str(meta.get("table", ""))
                    if (
                        t_name in self._table_map
                        and t_name not in retrieved_table_names
                        and len(retrieved_table_names) < top_tables + 1
                    ):
                        retrieved_table_names.append(t_name)

                col_res = collection.query(
                    query_texts=[enriched_query],
                    n_results=top_columns,
                    where={"type": "column"},
                )
                for meta in (col_res.get("metadatas") or [[]])[0]:
                    t_name = str(meta.get("table", ""))
                    c_name = str(meta.get("column", ""))
                    if t_name in self._table_map and c_name:
                        column_hints.append(f"{t_name}.{c_name}")
                        if (
                            t_name not in retrieved_table_names
                            and len(retrieved_table_names) < top_tables + 2
                        ):
                            retrieved_table_names.append(t_name)
                retrieval_source = "chromadb"
            except Exception as exc:
                logger.warning("schema_chroma_query_failed", error=str(exc))

        if not retrieved_table_names:
            retrieved_table_names = ["orders", "order_items"]

        connected_tables, join_edges = resolve_join_paths(retrieved_table_names)
        final_tables = [
            self._table_map[name] for name in connected_tables if name in self._table_map
        ]

        return RetrievedSchemaContext(
            tables=final_tables,
            allowed_tables=[table.name for table in final_tables],
            join_edges=join_edges,
            column_hints=column_hints,
            retrieval_source=retrieval_source,
        )
