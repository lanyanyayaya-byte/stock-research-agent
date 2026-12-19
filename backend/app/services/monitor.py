from __future__ import annotations

from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.llm_gateway import get_model_gateway
from app.models.session import ResearchSession
from app.models.trace import TraceRecord, TraceSpanRecord


async def get_monitor_overview(db: AsyncSession) -> dict[str, Any]:
    total_sess = (await db.execute(select(func.count(ResearchSession.id)))).scalar() or 0
    comp_sess = (
        await db.execute(select(func.count(ResearchSession.id)).where(ResearchSession.status == "completed"))
    ).scalar() or 0
    avg_dur = (
        await db.execute(select(func.avg(ResearchSession.duration_ms)).where(ResearchSession.status == "completed"))
    ).scalar() or 0.0

    total_traces = (await db.execute(select(func.count(TraceRecord.trace_id)))).scalar() or 0
    re_cnt = (
        await db.execute(select(func.count(TraceRecord.trace_id)).where(TraceRecord.reanalysis_triggered.is_(True)))
    ).scalar() or 0
    fb_cnt = (
        await db.execute(select(func.count(TraceRecord.trace_id)).where(TraceRecord.has_fallback.is_(True)))
    ).scalar() or 0

    return {
        "gateway": get_model_gateway().get_health_snapshot(),
        "total_sessions": int(total_sess),
        "completed_sessions": int(comp_sess),
        "reanalysis_rate_pct": round((re_cnt / total_traces) * 100.0, 1) if total_traces else 0.0,
        "fallback_rate_pct": round((fb_cnt / total_traces) * 100.0, 1) if total_traces else 0.0,
        "avg_duration_ms": round(float(avg_dur), 1),
    }


async def list_traces(db: AsyncSession, limit: int = 25) -> list[dict[str, Any]]:
    rows = (await db.execute(select(TraceRecord).order_by(desc(TraceRecord.created_at)).limit(limit))).scalars().all()
    return [
        {
            "trace_id": r.trace_id,
            "session_id": r.session_id,
            "user_query": r.user_query,
            "symbol": r.symbol,
            "horizon": r.horizon,
            "reanalysis_triggered": r.reanalysis_triggered,
            "has_fallback": r.has_fallback,
            "total_duration_ms": r.total_duration_ms,
            "total_tokens": r.prompt_tokens + r.completion_tokens,
            "status": r.status,
            "created_at": r.created_at.isoformat() if r.created_at else "",
        }
        for r in rows
    ]


async def get_trace_waterfall(db: AsyncSession, trace_id: str) -> dict[str, Any] | None:
    tr = await db.get(TraceRecord, trace_id)
    if tr is None:
        return None
    spans = (
        await db.execute(
            select(TraceSpanRecord).where(TraceSpanRecord.trace_id == trace_id).order_by(TraceSpanRecord.step_order)
        )
    ).scalars().all()
    return {
        "trace": {
            "trace_id": tr.trace_id,
            "session_id": tr.session_id,
            "user_query": tr.user_query,
            "symbol": tr.symbol,
            "horizon": tr.horizon,
            "reanalysis_triggered": tr.reanalysis_triggered,
            "has_fallback": tr.has_fallback,
            "total_duration_ms": tr.total_duration_ms,
            "prompt_tokens": tr.prompt_tokens,
            "completion_tokens": tr.completion_tokens,
            "total_tokens": tr.prompt_tokens + tr.completion_tokens,
            "status": tr.status,
            "created_at": tr.created_at.isoformat() if tr.created_at else "",
        },
        "spans": [
            {
                "step_order": s.step_order,
                "stage_name": s.stage_name,
                "node_name": s.node_name,
                "model_used": s.model_used,
                "fallback_from": s.fallback_from,
                "status": s.status,
                "start_offset_ms": s.start_offset_ms,
                "duration_ms": s.duration_ms,
                "tokens": s.tokens,
                "detail": s.detail_json,
            }
            for s in spans
        ],
    }
