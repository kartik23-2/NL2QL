"""Chat, session memory, KPI catalog, metrics, and admin reindex endpoints."""

import time
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Query, Request

from app.api.routes_health import get_app_settings
from app.api.schemas import ChartSpec, ChatRequest, ChatResponse, TabularData
from app.config import Settings
from app.container import AppContainer
from app.observability.logging import get_logger
from app.retrieval.schema_indexer import index_all_collections
from app.retrieval.schema_loader import load_kpis

router = APIRouter(prefix="/api/v1", tags=["ai2bi"])
logger = get_logger(__name__)


def get_container(request: Request) -> AppContainer:
    """Resolve initialized AppContainer from FastAPI app state."""
    container: AppContainer = request.app.state.container
    return container


@router.post("/chat", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    container: AppContainer = Depends(get_container),
) -> ChatResponse:
    """Execute conversational BI workflow for a user question."""
    request_id = f"req_{uuid4().hex[:12]}"
    start = time.perf_counter()

    # Check query cache only when session has no prior context (standalone fresh query)
    existing_ctx = await container.session_store.get_context(
        payload.user_id,
        payload.session_id,
    )
    if not existing_ctx and container.query_cache is not None:
        cached = await container.query_cache.get(payload.user_id, payload.message)
        if cached is not None:
            duration_ms = int((time.perf_counter() - start) * 1000)
            container.metrics.record("completed", duration_ms, cache_hit=True)
            cached["request_id"] = request_id
            cached["session_id"] = payload.session_id
            cached.setdefault("metadata", {})["cache_hit"] = True
            return ChatResponse.model_validate(cached)

    try:
        state_result: dict[str, Any] = await container.graph.ainvoke(
            {
                "request_id": request_id,
                "user_id": payload.user_id,
                "session_id": payload.session_id,
                "user_question": payload.message,
                "conversation_context": existing_ctx,
            }
        )
    except Exception as exc:
        duration_ms = int((time.perf_counter() - start) * 1000)
        container.metrics.record("error", duration_ms)
        logger.error(
            "chat_execution_error",
            request_id=request_id,
            session_id=payload.session_id,
            error_type=type(exc).__name__,
            error=str(exc),
        )
        return ChatResponse(
            request_id=request_id,
            session_id=payload.session_id,
            status="error",
            answer=f"Unable to process query right now ({type(exc).__name__}): {exc}",
            metadata={"total_ms": duration_ms, "cache_hit": False},
        )

    duration_ms = int((time.perf_counter() - start) * 1000)
    status_val = state_result.get("status", "error")
    repairs = int(state_result.get("repair_attempts", 0))
    container.metrics.record(status_val, duration_ms, repair_attempts=repairs, cache_hit=False)

    kpis_used = [k.get("name", "") for k in state_result.get("selected_kpis", [])]
    tables_used = list(state_result.get("allowed_tables", []))

    response = ChatResponse(
        request_id=request_id,
        session_id=payload.session_id,
        status=status_val,
        answer=state_result.get("final_answer", ""),
        question=state_result.get("clarification_question") or None,
        options=list(state_result.get("clarification_options", [])),
        sql=state_result.get("generated_sql") or None,
        data=TabularData(
            columns=list(state_result.get("query_columns", [])),
            rows=list(state_result.get("query_rows", [])),
        ),
        chart=ChartSpec.model_validate(state_result.get("chart_spec") or {}),
        metadata={
            "kpis": kpis_used,
            "tables": tables_used,
            "execution_ms": int(state_result.get("execution_ms", 0)),
            "total_ms": duration_ms,
            "repair_attempts": repairs,
            "cache_hit": False,
        },
    )

    if status_val == "completed" and not existing_ctx and container.query_cache is not None:
        await container.query_cache.set(
            payload.user_id,
            payload.message,
            response.model_dump(),
        )

    logger.info(
        "chat_completed",
        request_id=request_id,
        session_id=payload.session_id,
        status=status_val,
        duration_ms=duration_ms,
        repair_attempts=repairs,
    )
    return response


@router.get("/sessions/{session_id}")
async def get_session(
    session_id: str,
    user_id: str = Query(default="demo_user"),
    container: AppContainer = Depends(get_container),
) -> dict[str, Any]:
    """Retrieve stored conversation turns for a user session."""
    turns = await container.session_store.get_context(user_id, session_id)
    return {"user_id": user_id, "session_id": session_id, "turns": turns}


@router.delete("/sessions/{session_id}")
async def delete_session(
    session_id: str,
    user_id: str = Query(default="demo_user"),
    container: AppContainer = Depends(get_container),
) -> dict[str, str]:
    """Delete stored conversation turns for a user session."""
    await container.session_store.clear_session(user_id, session_id)
    return {"status": "deleted", "session_id": session_id}


@router.get("/kpis")
async def list_kpis() -> dict[str, Any]:
    """Return the semantic KPI glossary defined in data/kpis.yaml."""
    kpis = load_kpis()
    return {"count": len(kpis), "kpis": [kpi.model_dump() for kpi in kpis]}


@router.post("/admin/reindex")
async def reindex_schema(
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Re-index RetailPulse schema and KPI documents into ChromaDB."""
    counts = index_all_collections(settings)
    return {"status": "reindexed", "counts": counts}


@router.get("/metrics")
async def get_metrics(container: AppContainer = Depends(get_container)) -> dict[str, float | int]:
    """Return in-process latency and request counters."""
    return container.metrics.snapshot()
