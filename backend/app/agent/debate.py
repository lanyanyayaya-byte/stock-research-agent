from __future__ import annotations

from typing import Any

from app.agent.context import build_debate_messages
from app.agent.state import ResearchState
from app.core.llm_gateway import get_model_gateway
from app.core.tracing import trace_span
from app.schemas.agents import DebateTurn
from app.schemas.evidence import EvidenceSnapshot
from app.services.events import event_bus


async def bull_agent_node(state: ResearchState) -> dict[str, Any]:
    """STEP 05A: Bull Agent argues bullish case / rebuts Bear Agent using shared verified_dossier."""
    session_id = state["session_id"]
    event_bus.check_cancelled(session_id)

    round_no = state.get("current_debate_round", 0) + 1
    total_rounds = state.get("debate_rounds", 2)
    snapshot = EvidenceSnapshot.model_validate(state["evidence_snapshot"])
    valid_eids = [e.evidence_id for e in snapshot.evidences]
    transcript = list(state.get("debate_transcript") or [])
    bull_hist = list(state.get("bull_history") or [])

    msgs = build_debate_messages(
        role="bull",
        horizon=state.get("horizon", "1w"),
        round_no=round_no,
        total_rounds=total_rounds,
        verified_dossier=state["verified_dossier"],
        debate_transcript=transcript,
        valid_evidence_ids=valid_eids,
    )

    gateway = get_model_gateway()
    async with trace_span("STEP_05_多空交互辩论", f"bull_agent_r{round_no}") as span:
        turn, meta = await gateway.ainvoke_structured(msgs, DebateTurn, tier="primary")
        span.model_used = meta.model_used
        span.fallback_from = meta.fallback_from
        span.tokens = meta.total_tokens

    cites = [c for c in turn.cited_evidence_ids if c in valid_eids] or valid_eids[:2]
    entry = {
        "round_no": round_no,
        "speaker": "bull",
        "stance_title": turn.stance_title,
        "argument_text": turn.argument_text,
        "rebuttal_points": turn.rebuttal_points,
        "cited_evidence_ids": cites,
        "model_used": meta.model_used,
    }
    transcript.append(entry)
    bull_hist.append(entry)

    await event_bus.publish(
        session_id,
        "debate_turn",
        {
            "stage": 6,
            "turn": entry,
            "total_rounds": total_rounds,
            "detail": f"第 {round_no}/{total_rounds} 轮 · 看涨 Agent：{turn.stance_title}",
        },
    )

    return {
        "current_debate_round": round_no,
        "bull_history": bull_hist,
        "debate_transcript": transcript,
    }


async def bear_agent_node(state: ResearchState) -> dict[str, Any]:
    """STEP 05B: Bear Agent directly challenges Bull Agent and stress-tests downside risks."""
    session_id = state["session_id"]
    event_bus.check_cancelled(session_id)

    round_no = state.get("current_debate_round", 1)
    total_rounds = state.get("debate_rounds", 2)
    snapshot = EvidenceSnapshot.model_validate(state["evidence_snapshot"])
    valid_eids = [e.evidence_id for e in snapshot.evidences]
    transcript = list(state.get("debate_transcript") or [])
    bear_hist = list(state.get("bear_history") or [])

    msgs = build_debate_messages(
        role="bear",
        horizon=state.get("horizon", "1w"),
        round_no=round_no,
        total_rounds=total_rounds,
        verified_dossier=state["verified_dossier"],
        debate_transcript=transcript,
        valid_evidence_ids=valid_eids,
    )

    gateway = get_model_gateway()
    async with trace_span("STEP_05_多空交互辩论", f"bear_agent_r{round_no}") as span:
        turn, meta = await gateway.ainvoke_structured(msgs, DebateTurn, tier="primary")
        span.model_used = meta.model_used
        span.fallback_from = meta.fallback_from
        span.tokens = meta.total_tokens

    cites = [c for c in turn.cited_evidence_ids if c in valid_eids] or valid_eids[:2]
    entry = {
        "round_no": round_no,
        "speaker": "bear",
        "stance_title": turn.stance_title,
        "argument_text": turn.argument_text,
        "rebuttal_points": turn.rebuttal_points,
        "cited_evidence_ids": cites,
        "model_used": meta.model_used,
    }
    transcript.append(entry)
    bear_hist.append(entry)

    await event_bus.publish(
        session_id,
        "debate_turn",
        {
            "stage": 6,
            "turn": entry,
            "total_rounds": total_rounds,
            "detail": f"第 {round_no}/{total_rounds} 轮 · 看跌 Agent：{turn.stance_title}",
        },
    )

    if round_no >= total_rounds:
        await event_bus.publish(
            session_id,
            "stage_update",
            {
                "stage": 6,
                "title": "多空辩论",
                "status": "done",
                "detail": f"已完成 {total_rounds} 轮多空交互讨论，正在移交裁决判断 Agent…",
            },
        )

    return {
        "bear_history": bear_hist,
        "debate_transcript": transcript,
    }


def route_after_bear(state: ResearchState) -> str:
    current_round = state.get("current_debate_round", 1)
    target_rounds = state.get("debate_rounds", 2)
    if current_round < target_rounds:
        return "bull_agent"
    return "verdict_agent"
