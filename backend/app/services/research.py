from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import get_research_graph
from app.core.exceptions import ResearchCancelledError
from app.core.tracing import persist_trace, reset_trace, start_trace
from app.database import AsyncSessionLocal
from app.models.execution import (
    DebateRoundRecord,
    QualityReviewRecord,
    SubAgentRunRecord,
    VerdictReportRecord,
)
from app.models.session import EvidenceSnapshotRecord, ResearchSession
from app.schemas.research import ResearchCreateRequest
from app.services.events import event_bus
from app.services.exporter import render_markdown_report


async def create_session_record(db: AsyncSession, req: ResearchCreateRequest) -> ResearchSession:
    session_id = f"rs_{uuid.uuid4().hex[:10]}"
    row = ResearchSession(
        id=session_id,
        query=req.query.strip(),
        horizon=req.horizon,
        analysis_focus=req.analysis_focus,
        debate_rounds=req.debate_rounds,
        status="running",
        current_stage=1,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def execute_research_workflow(session_id: str, req: ResearchCreateRequest) -> None:
    """Background coroutine driving the 6-stage LangGraph workflow, persistence, and SSE notifications."""
    t0 = time.perf_counter()
    event_bus.clear_cancel(session_id)
    trace_ctx, token = start_trace(session_id=session_id, user_query=req.query, horizon=req.horizon)

    try:
        graph = get_research_graph()
        initial_state = {
            "session_id": session_id,
            "trace_id": trace_ctx.trace_id,
            "user_query": req.query.strip(),
            "horizon": req.horizon,
            "analysis_focus": req.analysis_focus,
            "debate_rounds": req.debate_rounds,
            "analyst_reports": {},
            "subagent_run_logs": [],
        }

        final_state = await graph.ainvoke(initial_state)
        dur_ms = round((time.perf_counter() - t0) * 1000, 1)

        snap = final_state.get("evidence_snapshot") or {}
        run_logs = final_state.get("subagent_run_logs") or []
        q_logs = final_state.get("quality_review_logs") or []
        debate_logs = final_state.get("debate_transcript") or []
        verdict = final_state.get("final_verdict") or {}
        active_assigns = final_state.get("active_assignments") or []

        session_meta = {
            "id": session_id,
            "query": req.query,
            "symbol": final_state.get("symbol", ""),
            "stock_name": final_state.get("stock_name", ""),
            "market": final_state.get("market_label", "CN"),
            "horizon": final_state.get("horizon", req.horizon),
            "analysis_focus": req.analysis_focus,
        }

        md_report = render_markdown_report(
            session_meta=session_meta,
            snapshot=snap,
            subagent_runs=run_logs,
            debate_rounds=debate_logs,
            verdict=verdict,
        )

        async with AsyncSessionLocal() as db:
            sess_row = await db.get(ResearchSession, session_id)
            if sess_row is not None:
                sess_row.symbol = final_state.get("symbol", "")
                sess_row.stock_name = final_state.get("stock_name", "")
                sess_row.market = final_state.get("market_label", "CN")
                sess_row.horizon = final_state.get("horizon", req.horizon)
                sess_row.reanalysis_count = int(final_state.get("reanalysis_count", 0))
                sess_row.selected_agents_json = [a["agent_id"] for a in active_assigns]
                sess_row.status = "completed"
                sess_row.current_stage = 7
                sess_row.direction_rating = verdict.get("direction_rating")
                sess_row.confidence = verdict.get("confidence")
                sess_row.trace_id = trace_ctx.trace_id
                sess_row.duration_ms = dur_ms
                sess_row.completed_at = datetime.now(timezone.utc)

            if snap:
                db.add(
                    EvidenceSnapshotRecord(
                        id=snap.get("snapshot_id", f"SNAP-{session_id}"),
                        session_id=session_id,
                        fact_sheet_json=snap.get("fact_sheet", {}),
                        evidences_json=snap.get("evidences", []),
                        kline_series_json=snap.get("kline_series", []),
                        missing_fields_json=snap.get("missing_fields", []),
                    )
                )

            for rlog in run_logs:
                db.add(
                    SubAgentRunRecord(
                        session_id=session_id,
                        attempt_round=int(rlog.get("attempt_round", 0)),
                        agent_id=rlog["agent_id"],
                        agent_name=rlog["agent_name"],
                        assigned_task=rlog["assigned_task"],
                        assigned_evidence_ids_json=rlog.get("assigned_evidence_ids", []),
                        local_context_preview_json=rlog.get("local_context_preview", {}),
                        report_json=rlog.get("report", {}),
                        duration_ms=float(rlog.get("duration_ms", 0.0)),
                        model_used=rlog.get("model_used", ""),
                    )
                )

            for qlog in q_logs:
                db.add(
                    QualityReviewRecord(
                        session_id=session_id,
                        attempt_round=int(qlog.get("attempt_round", 0)),
                        passed=bool(qlog.get("passed", True)),
                        review_summary=qlog.get("review_summary", ""),
                        issues_json=qlog.get("issues", []),
                        retry_agents_json=qlog.get("retry_agents", []),
                    )
                )

            for dlog in debate_logs:
                db.add(
                    DebateRoundRecord(
                        session_id=session_id,
                        round_no=int(dlog["round_no"]),
                        speaker=dlog["speaker"],
                        stance_title=dlog.get("stance_title", ""),
                        argument_text=dlog.get("argument_text", ""),
                        rebuttal_points_json=dlog.get("rebuttal_points", []),
                        cited_evidence_ids_json=dlog.get("cited_evidence_ids", []),
                        model_used=dlog.get("model_used", ""),
                    )
                )

            db.add(
                VerdictReportRecord(
                    session_id=session_id,
                    verdict_json=verdict,
                    markdown_content=md_report,
                )
            )
            await db.commit()
            await persist_trace(db, trace_ctx)

        await event_bus.publish(
            session_id,
            "research_completed",
            {
                "stage": 7,
                "verdict": verdict,
                "markdown_report": md_report,
                "duration_ms": dur_ms,
                "trace_id": trace_ctx.trace_id,
                "detail": f"研究完成：{verdict.get('direction_rating', '')}",
            },
        )

    except ResearchCancelledError as ce:
        trace_ctx.status = "cancelled"
        async with AsyncSessionLocal() as db:
            sess_row = await db.get(ResearchSession, session_id)
            if sess_row is not None:
                sess_row.status = "cancelled"
                sess_row.error_message = str(ce)
                sess_row.trace_id = trace_ctx.trace_id
                sess_row.duration_ms = round((time.perf_counter() - t0) * 1000, 1)
                await db.commit()
            await persist_trace(db, trace_ctx)
        await event_bus.publish(session_id, "research_cancelled", {"detail": str(ce)})

    except Exception as exc:
        trace_ctx.status = "error"
        err_text = f"{exc.__class__.__name__}: {str(exc)}"
        async with AsyncSessionLocal() as db:
            sess_row = await db.get(ResearchSession, session_id)
            if sess_row is not None:
                sess_row.status = "failed"
                sess_row.error_message = err_text
                sess_row.trace_id = trace_ctx.trace_id
                sess_row.duration_ms = round((time.perf_counter() - t0) * 1000, 1)
                await db.commit()
            await persist_trace(db, trace_ctx)
        await event_bus.publish(session_id, "research_error", {"error": str(exc)})

    finally:
        reset_trace(token)
        event_bus.clear_cancel(session_id)


async def list_research_sessions(db: AsyncSession, limit: int = 40) -> list[dict[str, Any]]:
    stmt = select(ResearchSession).order_by(desc(ResearchSession.created_at)).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": r.id,
            "query": r.query,
            "symbol": r.symbol,
            "stock_name": r.stock_name,
            "market": r.market,
            "horizon": r.horizon,
            "analysis_focus": r.analysis_focus,
            "debate_rounds": r.debate_rounds,
            "status": r.status,
            "current_stage": r.current_stage,
            "direction_rating": r.direction_rating,
            "confidence": r.confidence,
            "reanalysis_count": r.reanalysis_count,
            "selected_agents": r.selected_agents_json or [],
            "trace_id": r.trace_id,
            "duration_ms": r.duration_ms,
            "error_message": r.error_message,
            "created_at": r.created_at.isoformat() if r.created_at else "",
        }
        for r in rows
    ]


async def get_research_session_detail(db: AsyncSession, session_id: str) -> dict[str, Any] | None:
    sess = await db.get(ResearchSession, session_id)
    if sess is None:
        return None

    snap_row = (
        await db.execute(select(EvidenceSnapshotRecord).where(EvidenceSnapshotRecord.session_id == session_id))
    ).scalar_one_or_none()

    sub_rows = (
        await db.execute(
            select(SubAgentRunRecord)
            .where(SubAgentRunRecord.session_id == session_id)
            .order_by(SubAgentRunRecord.id)
        )
    ).scalars().all()

    qual_rows = (
        await db.execute(
            select(QualityReviewRecord)
            .where(QualityReviewRecord.session_id == session_id)
            .order_by(QualityReviewRecord.id)
        )
    ).scalars().all()

    deb_rows = (
        await db.execute(
            select(DebateRoundRecord)
            .where(DebateRoundRecord.session_id == session_id)
            .order_by(DebateRoundRecord.id)
        )
    ).scalars().all()

    verd_row = (
        await db.execute(select(VerdictReportRecord).where(VerdictReportRecord.session_id == session_id))
    ).scalar_one_or_none()

    snapshot_dict = None
    if snap_row is not None:
        snapshot_dict = {
            "snapshot_id": snap_row.id,
            "session_id": snap_row.session_id,
            "fact_sheet": snap_row.fact_sheet_json,
            "evidences": snap_row.evidences_json,
            "kline_series": snap_row.kline_series_json,
            "missing_fields": snap_row.missing_fields_json,
            "created_at": snap_row.created_at.isoformat() if snap_row.created_at else "",
        }

    # Deduplicate latest run per agent_id while preserving all runs in subagent_runs
    sub_list = [
        {
            "attempt_round": r.attempt_round,
            "agent_id": r.agent_id,
            "agent_name": r.agent_name,
            "assigned_task": r.assigned_task,
            "assigned_evidence_ids": r.assigned_evidence_ids_json,
            "local_context_preview": r.local_context_preview_json,
            "report": r.report_json,
            "duration_ms": r.duration_ms,
            "model_used": r.model_used,
        }
        for r in sub_rows
    ]

    return {
        "session": {
            "id": sess.id,
            "query": sess.query,
            "symbol": sess.symbol,
            "stock_name": sess.stock_name,
            "market": sess.market,
            "horizon": sess.horizon,
            "analysis_focus": sess.analysis_focus,
            "debate_rounds": sess.debate_rounds,
            "reanalysis_count": sess.reanalysis_count,
            "selected_agents": sess.selected_agents_json or [],
            "status": sess.status,
            "current_stage": sess.current_stage,
            "direction_rating": sess.direction_rating,
            "confidence": sess.confidence,
            "trace_id": sess.trace_id,
            "duration_ms": sess.duration_ms,
            "error_message": sess.error_message,
            "created_at": sess.created_at.isoformat() if sess.created_at else "",
        },
        "snapshot": snapshot_dict,
        "subagent_runs": sub_list,
        "quality_reviews": [
            {
                "attempt_round": q.attempt_round,
                "passed": q.passed,
                "review_summary": q.review_summary,
                "issues": q.issues_json,
                "retry_agents": q.retry_agents_json,
            }
            for q in qual_rows
        ],
        "debate_rounds": [
            {
                "round_no": d.round_no,
                "speaker": d.speaker,
                "stance_title": d.stance_title,
                "argument_text": d.argument_text,
                "rebuttal_points": d.rebuttal_points_json,
                "cited_evidence_ids": d.cited_evidence_ids_json,
                "model_used": d.model_used,
            }
            for d in deb_rows
        ],
        "verdict": verd_row.verdict_json if verd_row else None,
        "markdown_report": verd_row.markdown_content if verd_row else "",
    }


async def delete_research_session(db: AsyncSession, session_id: str) -> bool:
    sess = await db.get(ResearchSession, session_id)
    if sess is None:
        return False
    for model_cls in (
        EvidenceSnapshotRecord,
        SubAgentRunRecord,
        QualityReviewRecord,
        DebateRoundRecord,
        VerdictReportRecord,
    ):
        await db.execute(delete(model_cls).where(model_cls.session_id == session_id))
    await db.delete(sess)
    await db.commit()
    return True
