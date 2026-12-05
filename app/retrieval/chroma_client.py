"""ChromaDB client and free local embedding helpers."""

from typing import Any

import chromadb
from chromadb.api import ClientAPI
from chromadb.utils import embedding_functions

from app.config import Settings


def build_chroma_client(settings: Settings) -> ClientAPI:
    """Create an HTTP or persistent ChromaDB client from settings."""
    if settings.chroma_mode == "persistent":
        return chromadb.PersistentClient(path=settings.chroma_persist_dir)
    return chromadb.HttpClient(host=settings.chroma_host, port=settings.chroma_port)


def build_embedding_function(settings: Settings) -> Any:
    """Return a $0 local embedding function for ChromaDB."""
    if settings.embedding_provider == "ollama":
        root = settings.ollama_base_url.rstrip("/")
        if root.endswith("/v1"):
            root = root[:-3]
        return embedding_functions.OllamaEmbeddingFunction(
            url=f"{root}/api/embeddings",
            model_name=settings.embedding_model,
        )
    return embedding_functions.DefaultEmbeddingFunction()
