"""Load RetailPulse schema catalog and KPI glossary into RAG documents."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from app.retrieval.join_graph import APPROVED_JOIN_EDGES

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA_DOC_PATH = ROOT_DIR / "data" / "schema_docs" / "retailpulse.yaml"
DEFAULT_KPI_PATH = ROOT_DIR / "data" / "kpis.yaml"


class ForeignKeyDoc(BaseModel):
    """Foreign key relationship description."""

    column: str
    references: str


class ColumnDoc(BaseModel):
    """Column metadata for RAG indexing and SQL prompting."""

    name: str
    type: str
    description: str


class TableDoc(BaseModel):
    """Table metadata for RAG indexing and SQL prompting."""

    name: str
    domain: str
    description: str
    primary_key: str
    foreign_keys: list[ForeignKeyDoc] = Field(default_factory=list)
    business_terms: list[str] = Field(default_factory=list)
    columns: list[ColumnDoc] = Field(default_factory=list)


class SchemaCatalog(BaseModel):
    """Top-level RetailPulse schema catalog."""

    schema_name: str = Field(alias="schema")
    tables: list[TableDoc]


class KPIDefinition(BaseModel):
    """Semantic KPI definition from data/kpis.yaml."""

    name: str
    display_name: str
    description: str
    formula: str
    filter_hint: str | None = None
    synonyms: list[str] = Field(default_factory=list)
    required_tables: list[str] = Field(default_factory=list)
    grain: str = "order"
    format: str = "number"
    ambiguous_group: str | None = None


@dataclass(frozen=True)
class IndexableDocument:
    """Normalized document ready for ChromaDB insertion."""

    doc_id: str
    text: str
    metadata: dict[str, str]


@lru_cache(maxsize=1)
def load_schema_catalog(path: Path = DEFAULT_SCHEMA_DOC_PATH) -> SchemaCatalog:
    """Load and validate schema metadata from YAML."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return SchemaCatalog.model_validate(raw)


@lru_cache(maxsize=1)
def load_kpis(path: Path = DEFAULT_KPI_PATH) -> list[KPIDefinition]:
    """Load and validate KPI definitions from YAML."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [KPIDefinition.model_validate(item) for item in raw]


def format_table_prompt_block(table: TableDoc) -> str:
    """Format a compact, SQL-ready table summary for prompts."""
    cols = ", ".join(f"{col.name} ({col.type})" for col in table.columns)
    fks = ", ".join(f"{fk.column} -> {fk.references}" for fk in table.foreign_keys) or "None"
    return (
        f"Table: {table.name} ({table.description})\n"
        f"PK: {table.primary_key} | FKs: {fks}\n"
        f"Columns: {cols}"
    )


def build_schema_documents(catalog: SchemaCatalog) -> list[IndexableDocument]:
    """Build TABLE, COLUMN, and JOIN documents for vector indexing."""
    docs: list[IndexableDocument] = []
    for table in catalog.tables:
        col_names = ", ".join(col.name for col in table.columns)
        fks = ", ".join(f"{fk.column} -> {fk.references}" for fk in table.foreign_keys) or "None"
        terms = ", ".join(table.business_terms)
        table_text = (
            f"TYPE: table\nTABLE: {table.name}\nDOMAIN: {table.domain}\n"
            f"DESCRIPTION: {table.description}\nPRIMARY KEY: {table.primary_key}\n"
            f"FOREIGN KEYS: {fks}\nCOLUMNS: {col_names}\nBUSINESS TERMS: {terms}"
        )
        docs.append(
            IndexableDocument(
                doc_id=f"table:{table.name}",
                text=table_text,
                metadata={
                    "type": "table",
                    "schema": catalog.schema_name,
                    "table": table.name,
                    "domain": table.domain,
                },
            )
        )

        for col in table.columns:
            col_text = (
                f"TYPE: column\nTABLE: {table.name}\nCOLUMN: {col.name}\n"
                f"DATA TYPE: {col.type}\nDESCRIPTION: {col.description}\n"
                f"BUSINESS TERMS: {terms}"
            )
            docs.append(
                IndexableDocument(
                    doc_id=f"column:{table.name}.{col.name}",
                    text=col_text,
                    metadata={
                        "type": "column",
                        "schema": catalog.schema_name,
                        "table": table.name,
                        "column": col.name,
                        "domain": table.domain,
                    },
                )
            )

    for edge in APPROVED_JOIN_EDGES:
        join_text = (
            f"TYPE: join\nSOURCE: {edge.source}\nTARGET: {edge.target}\n"
            f"CONDITION: {edge.condition}\nCARDINALITY: {edge.cardinality}"
        )
        docs.append(
            IndexableDocument(
                doc_id=f"join:{edge.source}->{edge.target}",
                text=join_text,
                metadata={
                    "type": "join",
                    "source": edge.source,
                    "target": edge.target,
                    "table": edge.source,
                },
            )
        )
    return docs


def build_kpi_documents(kpis: list[KPIDefinition]) -> list[IndexableDocument]:
    """Build KPI documents for semantic retrieval."""
    docs: list[IndexableDocument] = []
    for kpi in kpis:
        synonyms = ", ".join(kpi.synonyms)
        tables = ", ".join(kpi.required_tables)
        kpi_text = (
            f"TYPE: kpi\nKPI: {kpi.name}\nDISPLAY NAME: {kpi.display_name}\n"
            f"DESCRIPTION: {kpi.description}\nFORMULA: {kpi.formula.strip()}\n"
            f"SYNONYMS: {synonyms}\nREQUIRED TABLES: {tables}"
        )
        docs.append(
            IndexableDocument(
                doc_id=f"kpi:{kpi.name}",
                text=kpi_text,
                metadata={
                    "type": "kpi",
                    "kpi_name": kpi.name,
                    "ambiguous_group": kpi.ambiguous_group or "",
                },
            )
        )
    return docs
