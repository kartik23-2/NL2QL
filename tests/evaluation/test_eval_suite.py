"""Offline evaluation suite verifying retrieval recall, ambiguity, and SQL safety."""

import chromadb

from scripts.evaluate import run_offline_evaluation
from tests.unit.test_retrieval import DeterministicHashEmbedding


def test_offline_evaluation_meets_baseline_thresholds() -> None:
    """Schema retrieval, KPI lookup, clarification, and unsafe SQL blocking pass baseline."""
    client = chromadb.EphemeralClient()
    embedder = DeterministicHashEmbedding()
    summary = run_offline_evaluation(client=client, embedding_fn=embedder)

    assert summary.retrieval_table_recall >= 0.90
    assert summary.kpi_top5_recall >= 0.90
    assert summary.clarification_accuracy == 1.0
    assert summary.unsafe_rejection_rate == 1.0
