"""KPI semantic retriever combining glossary synonym matching and ChromaDB."""

import re
from typing import Any

from chromadb.api import ClientAPI

from app.config import Settings
from app.observability.logging import get_logger
from app.retrieval.chroma_client import build_chroma_client, build_embedding_function
from app.retrieval.schema_loader import KPIDefinition, load_kpis

logger = get_logger(__name__)
_WORD_RE = re.compile(r"[a-z0-9_]+")


def _words(text: str) -> set[str]:
    return set(_WORD_RE.findall(text.lower()))


class KPIRetriever:
    """Retrieves candidate KPIs from ChromaDB and explicit business synonyms."""

    def __init__(
        self,
        settings: Settings,
        client: ClientAPI | None = None,
        embedding_fn: Any | None = None,
        kpis: list[KPIDefinition] | None = None,
    ) -> None:
        self.settings = settings
        self._client = client
        self._embedding_fn = embedding_fn
        self.kpis = kpis or load_kpis()
        self._kpi_map: dict[str, KPIDefinition] = {kpi.name: kpi for kpi in self.kpis}

    def _get_collection(self) -> Any | None:
        try:
            client = self._client or build_chroma_client(self.settings)
            embedder = self._embedding_fn or build_embedding_function(self.settings)
            return client.get_collection(
                name=self.settings.chroma_collection_kpi,
                embedding_function=embedder,
            )
        except Exception as exc:
            logger.warning("kpi_chroma_unavailable_using_glossary_fallback", error=str(exc))
            return None

    def _score_synonyms(self, question: str) -> list[tuple[int, KPIDefinition]]:
        q_lower = question.lower()
        q_words = _words(question)
        scored: list[tuple[int, KPIDefinition]] = []
        for kpi in self.kpis:
            score = 0
            if kpi.name.replace("_", " ") in q_lower or kpi.name in q_lower:
                score += 10
            if kpi.display_name.lower() in q_lower:
                score += 9
            for syn in kpi.synonyms:
                syn_l = syn.lower()
                if re.search(rf"\b{re.escape(syn_l)}\b", q_lower):
                    score += 6 + len(syn_l.split())
                elif _words(syn_l) & q_words:
                    score += 2
            if score > 0:
                scored.append((score, kpi))
        scored.sort(key=lambda item: (-item[0], item[1].name))
        return scored

    def retrieve(self, question: str, top_k: int = 5) -> list[KPIDefinition]:
        """Return ranked candidate KPIs matching the question."""
        candidates: dict[str, KPIDefinition] = {}

        for _, kpi in self._score_synonyms(question)[:top_k]:
            candidates[kpi.name] = kpi

        collection = self._get_collection()
        if collection is not None:
            try:
                res = collection.query(query_texts=[question], n_results=top_k)
                for meta in (res.get("metadatas") or [[]])[0]:
                    kpi_name = str(meta.get("kpi_name", ""))
                    if kpi_name in self._kpi_map and kpi_name not in candidates:
                        candidates[kpi_name] = self._kpi_map[kpi_name]
            except Exception as exc:
                logger.warning("kpi_chroma_query_failed", error=str(exc))

        return list(candidates.values())[:top_k]
