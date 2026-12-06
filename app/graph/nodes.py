"""LangGraph node implementations and dependency container for AI2BI."""

from dataclasses import dataclass
from typing import Any, Protocol

from app.agents.coding_agent import CodingAgent, RepairAgent
from app.agents.formatter import ResultFormatterAgent
from app.agents.kpi_clarifier import KPIClarifierAgent
from app.agents.supervisor import SupervisorAgent
from app.config import Settings
from app.graph.state import AI2BIState
from app.observability.logging import get_logger
from app.retrieval.schema_loader import KPIDefinition
from app.retrieval.schema_retriever import RetrievedSchemaContext, SchemaRetriever
from app.sql.executor import SQLExecutionError, SQLExecutor
from app.sql.policies import SQLPolicyConfig, UnsafeSQL
from app.sql.validator import validate_sql

logger = get_logger(__name__)


class SessionStoreProtocol(Protocol):
    """Abstract session memory interface (implemented by Redis in Feature 7)."""

    async def get_context(self, user_id: str, session_id: str) -> list[dict[str, Any]]:
        """Fetch recent semantic turns for a user session."""
        ...

    async def append_turn(
        self,
        user_id: str,
        session_id: str,
        turn: dict[str, Any],
    ) -> None:
        """Persist a semantic turn for a user session."""
        ...


@dataclass
class GraphDependencies:
    """Runtime dependencies injected into AI2BI LangGraph nodes."""

    settings: Settings
    supervisor: SupervisorAgent
    kpi_clarifier: KPIClarifierAgent
    schema_retriever: SchemaRetriever
    coding_agent: CodingAgent
    repair_agent: RepairAgent
    sql_executor: SQLExecutor
    formatter: ResultFormatterAgent
    session_store: SessionStoreProtocol | None = None


def _reconstruct_schema_context(
    state: AI2BIState,
    retriever: SchemaRetriever,
) -> RetrievedSchemaContext:
    """Rebuild RetrievedSchemaContext from graph state for coding/repair nodes."""
    allowed = state.get("allowed_tables", [])
    kpis = [KPIDefinition.model_validate(item) for item in state.get("selected_kpis", [])]
    if allowed:
        table_map = {t.name: t for t in retriever.catalog.tables}
        tables = [table_map[name] for name in allowed if name in table_map]
        if tables:
            from app.retrieval.join_graph import resolve_join_paths

            connected, edges = resolve_join_paths([t.name for t in tables])
            return RetrievedSchemaContext(
                tables=[table_map[name] for name in connected if name in table_map],
                allowed_tables=connected,
                join_edges=edges,
                column_hints=[],
                retrieval_source="state",
            )
    return retriever.retrieve(state.get("normalized_question", ""), selected_kpis=kpis)


def make_nodes(deps: GraphDependencies) -> dict[str, Any]:
    """Create bound async node callables for StateGraph registration."""
    policy = SQLPolicyConfig(
        max_length=deps.settings.sql_max_length,
        max_rows=deps.settings.sql_max_rows,
        statement_timeout_ms=deps.settings.sql_statement_timeout_ms,
    )

    async def load_memory(state: AI2BIState) -> dict[str, Any]:
        if "conversation_context" in state:
            return {"conversation_context": state["conversation_context"]}
        if deps.session_store is None:
            return {"conversation_context": []}
        ctx = await deps.session_store.get_context(
            state.get("user_id", "demo_user"),
            state.get("session_id", "default"),
        )
        return {"conversation_context": ctx}

    async def supervisor_node(state: AI2BIState) -> dict[str, Any]:
        question = state.get("user_question", "")
        decision = await deps.supervisor.run(question, state.get("conversation_context", []))
        logger.info(
            "supervisor_routed",
            request_id=state.get("request_id"),
            intent=decision.intent,
            requires_context=decision.requires_context,
        )
        return {
            "intent": decision.intent,
            "normalized_question": decision.rewritten_question or question,
            "intent_reason": decision.reason,
        }

    async def kpi_clarifier_node(state: AI2BIState) -> dict[str, Any]:
        question = state.get("normalized_question") or state.get("user_question", "")
        decision, candidates = await deps.kpi_clarifier.run(question)
        cand_dicts = [c.model_dump() for c in candidates]
        if decision.status == "needs_clarification":
            return {
                "kpi_candidates": cand_dicts,
                "selected_kpis": [],
                "needs_clarification": True,
                "clarification_question": decision.clarification_question,
                "clarification_options": decision.options,
            }

        selected = [c.model_dump() for c in candidates if c.name in decision.selected_kpi_names]
        return {
            "kpi_candidates": cand_dicts,
            "selected_kpis": selected,
            "needs_clarification": False,
            "clarification_question": "",
            "clarification_options": [],
        }

    async def ask_clarification_node(state: AI2BIState) -> dict[str, Any]:
        question = state.get("clarification_question") or "Could you clarify which metric you want?"
        return {
            "status": "clarification_required",
            "final_answer": question,
            "chart_spec": {"chart_type": "none", "x_column": None, "y_columns": [], "title": None},
        }

    async def schema_retriever_node(state: AI2BIState) -> dict[str, Any]:
        question = state.get("normalized_question") or state.get("user_question", "")
        selected_kpis = [
            KPIDefinition.model_validate(item) for item in state.get("selected_kpis", [])
        ]
        ctx = deps.schema_retriever.retrieve(question, selected_kpis=selected_kpis)
        return {
            "retrieved_schema": [t.model_dump() for t in ctx.tables],
            "allowed_tables": ctx.allowed_tables,
            "join_paths": [
                {
                    "source": e.source,
                    "target": e.target,
                    "condition": e.condition,
                    "cardinality": e.cardinality,
                }
                for e in ctx.join_edges
            ],
            "schema_prompt_context": ctx.format_for_prompt(),
        }

    async def coding_agent_node(state: AI2BIState) -> dict[str, Any]:
        question = state.get("normalized_question") or state.get("user_question", "")
        selected_kpis = [
            KPIDefinition.model_validate(item) for item in state.get("selected_kpis", [])
        ]
        schema_ctx = _reconstruct_schema_context(state, deps.schema_retriever)
        summary_lines = [
            f"User: {turn.get('user', '')} | kpi={turn.get('resolved_kpi', '')}"
            for turn in state.get("conversation_context", [])[-3:]
        ]
        generated = await deps.coding_agent.run(
            question=question,
            kpis=selected_kpis,
            schema_context=schema_ctx,
            conversation_summary="\n".join(summary_lines),
        )
        return {
            "generated_sql": generated.sql,
            "sql_explanation": generated.explanation,
            "sql_assumptions": generated.assumptions,
            "repair_attempts": state.get("repair_attempts", 0),
        }

    async def sql_validator_node(state: AI2BIState) -> dict[str, Any]:
        sql = state.get("generated_sql", "")
        allowed = set(state.get("allowed_tables", []))
        try:
            validated = validate_sql(sql, allowed_tables=allowed, policy=policy)
            return {
                "generated_sql": validated.sql,
                "sql_valid": True,
                "validation_errors": [],
                "error": None,
            }
        except UnsafeSQL as exc:
            logger.warning(
                "sql_validation_rejected",
                request_id=state.get("request_id"),
                reason=str(exc),
            )
            return {
                "sql_valid": False,
                "validation_errors": [str(exc)],
                "error": str(exc),
            }

    async def repair_agent_node(state: AI2BIState) -> dict[str, Any]:
        attempts = int(state.get("repair_attempts", 0)) + 1
        question = state.get("normalized_question") or state.get("user_question", "")
        selected_kpis = [
            KPIDefinition.model_validate(item) for item in state.get("selected_kpis", [])
        ]
        schema_ctx = _reconstruct_schema_context(state, deps.schema_retriever)
        err_list = state.get("validation_errors") or [state.get("error") or "Invalid SQL"]
        repaired = await deps.repair_agent.run(
            question=question,
            previous_sql=state.get("generated_sql", ""),
            sanitized_error="; ".join(err_list),
            kpis=selected_kpis,
            schema_context=schema_ctx,
            attempt=attempts,
            max_attempts=deps.settings.sql_max_repair_attempts,
        )
        return {
            "generated_sql": repaired.sql,
            "sql_explanation": repaired.explanation,
            "sql_assumptions": repaired.assumptions,
            "repair_attempts": attempts,
            "error": None,
        }

    async def sql_executor_node(state: AI2BIState) -> dict[str, Any]:
        sql = state.get("generated_sql", "")
        try:
            res = await deps.sql_executor.execute(sql)
            logger.info(
                "sql_executed",
                request_id=state.get("request_id"),
                execution_ms=res.execution_ms,
                row_count=res.row_count,
            )
            return {
                "query_columns": res.columns,
                "query_rows": res.rows,
                "execution_ms": res.execution_ms,
                "error": None,
            }
        except SQLExecutionError as exc:
            logger.warning(
                "sql_execution_failed",
                request_id=state.get("request_id"),
                error=str(exc),
            )
            return {
                "error": str(exc),
                "validation_errors": [str(exc)],
                "sql_valid": False,
            }

    async def result_formatter_node(state: AI2BIState) -> dict[str, Any]:
        if state.get("intent") == "unsupported":
            reason = (
                state.get("intent_reason")
                or "The analytics assistant supports read-only queries and cannot modify records."
            )
            return {
                "status": "rejected",
                "final_answer": reason,
                "generated_sql": "",
                "query_columns": [],
                "query_rows": [],
                "chart_spec": {
                    "chart_type": "none",
                    "x_column": None,
                    "y_columns": [],
                    "title": None,
                },
            }

        if state.get("error") or not state.get("sql_valid"):
            return {
                "status": "error",
                "final_answer": "I couldn't safely generate a valid query for this request.",
                "query_columns": [],
                "query_rows": [],
                "chart_spec": {
                    "chart_type": "none",
                    "x_column": None,
                    "y_columns": [],
                    "title": None,
                },
            }

        columns = state.get("query_columns", [])
        rows = state.get("query_rows", [])
        answer, chart = await deps.formatter.format_success(
            question=state.get("normalized_question") or state.get("user_question", ""),
            columns=columns,
            rows=rows,
            sql_explanation=state.get("sql_explanation", ""),
        )
        return {
            "status": "completed",
            "final_answer": answer,
            "chart_spec": chart.model_dump(),
        }

    async def save_memory(state: AI2BIState) -> dict[str, Any]:
        if deps.session_store is None:
            return {}
        selected_names = [k.get("name", "") for k in state.get("selected_kpis", [])]
        turn = {
            "user": state.get("user_question", ""),
            "normalized_question": state.get("normalized_question", ""),
            "resolved_kpi": selected_names[0] if selected_names else "",
            "status": state.get("status", "completed"),
            "pending_clarification": state.get("clarification_question", ""),
        }
        await deps.session_store.append_turn(
            state.get("user_id", "demo_user"),
            state.get("session_id", "default"),
            turn,
        )
        return {}

    return {
        "load_memory": load_memory,
        "supervisor": supervisor_node,
        "kpi_clarifier": kpi_clarifier_node,
        "ask_clarification": ask_clarification_node,
        "schema_retriever": schema_retriever_node,
        "coding_agent": coding_agent_node,
        "sql_validator": sql_validator_node,
        "repair_agent": repair_agent_node,
        "sql_executor": sql_executor_node,
        "result_formatter": result_formatter_node,
        "save_memory": save_memory,
    }
