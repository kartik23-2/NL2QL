"""KPI Clarifier agent that grounds business terms against data/kpis.yaml."""

import re
from typing import Literal

from pydantic import BaseModel, Field

from app.llm.base import LLMProvider
from app.retrieval.kpi_retriever import KPIRetriever
from app.retrieval.schema_loader import KPIDefinition

KPI_CLARIFIER_PROMPT = """You are the KPI Semantic Resolver for AI2BI.
Given a user's business question and retrieved KPI definitions, select the exact KPI name(s)
from the provided candidates OR request clarification if the user's phrasing is genuinely ambiguous
between two competing definitions (for example: "revenue" -> Gross Revenue vs Net Revenue,
or "churn" -> 30-day vs 90-day churn).

Rules:
1. Never invent KPI names outside the supplied candidates.
2. If the user explicitly specified "net", "gross", "30", "90", or a specific metric,
   resolve directly.
3. Only ask for clarification when ambiguity materially changes the SQL formula.
"""


class KPIClarificationDecision(BaseModel):
    """Structured output for KPI selection or clarification."""

    status: Literal["resolved", "needs_clarification"]
    selected_kpi_names: list[str] = Field(default_factory=list)
    clarification_question: str = ""
    options: list[str] = Field(default_factory=list)


def _detect_direct_ambiguity(
    question: str,
    candidates: list[KPIDefinition],
) -> KPIClarificationDecision | None:
    """Deterministically catch classic ambiguous terms like bare 'revenue' or 'churn'."""
    q_lower = question.lower()
    groups: dict[str, list[KPIDefinition]] = {}
    for kpi in candidates:
        if kpi.ambiguous_group:
            groups.setdefault(kpi.ambiguous_group, []).append(kpi)

    if "revenue" in groups and len(groups["revenue"]) >= 2:
        has_qualifier = bool(
            re.search(r"\b(gross|net|after\s+refund|before\s+discount)\b", q_lower)
        )
        if not has_qualifier and re.search(r"\b(revenue|sales)\b", q_lower):
            opts = [kpi.display_name for kpi in groups["revenue"][:3]]
            return KPIClarificationDecision(
                status="needs_clarification",
                clarification_question="Do you mean Gross Revenue or Net Revenue?",
                options=opts,
            )

    if "churn" in groups and len(groups["churn"]) >= 2:
        has_window = bool(re.search(r"\b(30|90|thirty|ninety)\b", q_lower))
        if not has_window and "churn" in q_lower:
            opts = [kpi.display_name for kpi in groups["churn"][:3]]
            return KPIClarificationDecision(
                status="needs_clarification",
                clarification_question=(
                    "Should customer churn mean no purchase for 30 days or 90 days?"
                ),
                options=opts,
            )

    return None


def _match_unambiguous_kpis(
    question: str,
    candidates: list[KPIDefinition],
) -> list[str]:
    """Deterministically resolve exact or unique KPI matches to avoid an LLM call."""
    q_lower = question.lower()
    matched: list[str] = []
    for kpi in candidates:
        canonical = kpi.name.replace("_", " ")
        if (
            re.search(rf"\b{re.escape(canonical)}\b", q_lower)
            or re.search(rf"\b{re.escape(kpi.display_name.lower())}\b", q_lower)
            or re.search(rf"\b{re.escape(kpi.name)}\b", q_lower)
        ):
            matched.append(kpi.name)
            continue

        for syn in kpi.synonyms:
            syn_l = syn.lower().strip()
            # Skip generic single-word synonyms on ambiguous groups (handled above).
            if kpi.ambiguous_group and len(syn_l.split()) == 1:
                continue
            if re.search(rf"\b{re.escape(syn_l)}\b", q_lower):
                matched.append(kpi.name)
                break

    if matched:
        return matched
    if len(candidates) == 1:
        return [candidates[0].name]
    return []


class KPIClarifierAgent:
    """Resolves business metrics or asks a focused clarification question."""

    def __init__(self, llm: LLMProvider, retriever: KPIRetriever) -> None:
        self.llm = llm
        self.retriever = retriever

    async def run(self, question: str) -> tuple[KPIClarificationDecision, list[KPIDefinition]]:
        """Retrieve candidate KPIs and either resolve or request clarification."""
        candidates = self.retriever.retrieve(question, top_k=5)
        if not candidates:
            return (
                KPIClarificationDecision(status="resolved", selected_kpi_names=[]),
                [],
            )

        ambiguous = _detect_direct_ambiguity(question, candidates)
        if ambiguous is not None:
            return ambiguous, candidates

        deterministic = _match_unambiguous_kpis(question, candidates)
        if deterministic:
            return (
                KPIClarificationDecision(
                    status="resolved",
                    selected_kpi_names=deterministic,
                ),
                candidates,
            )

        candidate_lines = "\n".join(
            f"- {kpi.name} ({kpi.display_name}): {kpi.description} | synonyms={kpi.synonyms}"
            for kpi in candidates
        )
        decision = await self.llm.structured_generate(
            system_prompt=KPI_CLARIFIER_PROMPT,
            user_prompt=f"QUESTION:\n{question}\n\nCANDIDATE KPIS:\n{candidate_lines}",
            output_schema=KPIClarificationDecision,
        )
        valid_names = {kpi.name for kpi in candidates}
        filtered_names = [name for name in decision.selected_kpi_names if name in valid_names]
        if decision.status == "resolved" and not filtered_names:
            filtered_names = [candidates[0].name]

        return (
            KPIClarificationDecision(
                status=decision.status,
                selected_kpi_names=filtered_names,
                clarification_question=decision.clarification_question,
                options=decision.options,
            ),
            candidates,
        )
