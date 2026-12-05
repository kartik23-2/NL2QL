"""CLI script to index RetailPulse schema and KPI documents into ChromaDB."""

from app.config import get_settings
from app.retrieval.schema_indexer import index_all_collections


def main() -> None:
    """Index schema and KPI collections and print document counts."""
    settings = get_settings()
    counts = index_all_collections(settings)
    for key, count in counts.items():
        print(f"{key}: {count}")


if __name__ == "__main__":
    main()
