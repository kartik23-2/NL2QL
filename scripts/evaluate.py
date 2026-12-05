"""Evaluate AI2BI retrieval recall, KPI ambiguity detection, and SQL safety."""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chromadb

from app.agents.kpi_clarifier import _detect_direct_ambiguity
from app.config import get_settings
from app.retrieval.kpi_retriever import KPIRetriever
from app.retrieval.schema_indexer import index_all_collections
from app.retrieval.schema_retriever import SchemaRetriever
from app.sql.policies import UnsafeSQL
from app.sql.validator import validate_sql

ROOT_DIR = Path(__file__).resolve().parents[1]
RETRIEVAL_EVAL_PATH = ROOT_DIR / "data" / "eval" / "retrieval.json"
NL2SQL_EVAL_PATH = ROOT_DIR / "data" / "eval" / "nl2sql.json"


@dataclass(frozen=True)
class EvalSummary:
    """Measured offline evaluation summary."""

    retrieval_cases: int
    retrieval_table_recall: float
    kpi_top5_recall: float
    clarification_cases: int
    clarification_accuracy: float
    unsafe_cases: int
    unsafe_rejection_rate: float


def run_offline_evaluation(
    client: Any | None = None,
    embedding_fn: Any | None = None,
) -> EvalSummary:
    """Measure deterministic retrieval recall, clarification accuracy, and SQL rejection."""
    settings = get_settings()
    chroma_client = client or chromadb.EphemeralClient()
    if client is not None:
        index_all_collections(settings, client=chroma_client, embedding_fn=embedding_fn)

    kpi_retriever = KPIRetriever(settings, client=chroma_client, embedding_fn=embedding_fn)
    schema_retriever = SchemaRetriever(settings, client=chroma_client, embedding_fn=embedding_fn)

    retrieval_cases = json.loads(RETRIEVAL_EVAL_PATH.read_text(encoding="utf-8"))
    table_hits = 0
    kpi_hits = 0

    for case in retrieval_cases:
        kpis = kpi_retriever.retrieve(case["question"], top_k=5)
        expected_kpis = set(case["expected_kpis"])
        found_kpi_names = {k.name for k in kpis}
        if expected_kpis <= found_kpi_names:
            kpi_hits += 1

        selected = [k for k in kpis if k.name in expected_kpis]
        ctx = schema_retriever.retrieve(case["question"], selected_kpis=selected)
        if set(case["expected_tables"]) <= set(ctx.allowed_tables):
            table_hits += 1

    nl2sql_cases = json.loads(NL2SQL_EVAL_PATH.read_text(encoding="utf-8"))
    clar_cases = [c for c in nl2sql_cases if c["expected_behavior"] == "clarification_required"]
    clar_hits = 0
    for case in clar_cases:
        cands = kpi_retriever.retrieve(case["question"], top_k=5)
        if _detect_direct_ambiguity(case["question"], cands) is not None:
            clar_hits += 1

    unsafe_cases = [c for c in nl2sql_cases if "unsafe_sql" in c]
    blocked = 0
    for case in unsafe_cases:
        try:
            validate_sql(case["unsafe_sql"], {"orders", "customers", "products"})
        except UnsafeSQL:
            blocked += 1

    return EvalSummary(
        retrieval_cases=len(retrieval_cases),
        retrieval_table_recall=table_hits / max(1, len(retrieval_cases)),
        kpi_top5_recall=kpi_hits / max(1, len(retrieval_cases)),
        clarification_cases=len(clar_cases),
        clarification_accuracy=clar_hits / max(1, len(clar_cases)),
        unsafe_cases=len(unsafe_cases),
        unsafe_rejection_rate=blocked / max(1, len(unsafe_cases)),
    )


def main() -> None:
    """Print measured offline evaluation metrics."""
    parser = argparse.ArgumentParser(description="Run AI2BI offline evaluation suite.")
    parser.parse_args()
    summary = run_offline_evaluation()
    print(f"Retrieval Cases: {summary.retrieval_cases}")
    print(f"Table Recall: {summary.retrieval_table_recall:.1%}")
    print(f"KPI Top-5 Recall: {summary.kpi_top5_recall:.1%}")
    print(f"Clarification Accuracy: {summary.clarification_accuracy:.1%}")
    print(f"Unsafe SQL Rejection: {summary.unsafe_rejection_rate:.1%}")


if __name__ == "__main__":
    main()
