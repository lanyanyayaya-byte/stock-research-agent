from __future__ import annotations

from typing import Any

from langgraph.types import Send

from app.agent.context import build_supervisor_messages
from app.agent.state import ResearchState, SubAgentWorkerInput
from app.agent.subagents.registry import PREDEFINED_SUBAGENTS, get_subagent_pool_catalog
from app.core.llm_gateway import get_model_gateway
from app.core.tracing import trace_span
from app.schemas.agents import SupervisorPlan
from app.schemas.evidence import EvidenceSnapshot
from app.services.events import event_bus


def _default_fallback_assignments(horizon: str, focus: str, valid_eids: list[str]) -> list[dict[str, Any]]:
    def _filter_eids(candidates: tuple[str, ...]) -> list[str]:
        matched = [c for c in candidates if c in valid_eids]
        return matched or valid_eids[:2]

    if focus == "technical":
        chosen = ["technical", "sentiment"]
    elif focus == "fundamental":
        chosen = ["fundamental", "catalyst"]
    elif horizon == "1w":
        chosen = ["technical", "sentiment", "catalyst"]
    else:
        chosen = ["technical", "fundamental", "catalyst", "sentiment"]

    out = []
    for aid in chosen:
        spec = PREDEFINED_SUBAGENTS[aid]
        out.append(
            {
                "agent_id": aid,
                "task_instruction": f"针对未来{'一周' if horizon == '1w' else '一月'}周期，完成{spec.specialty}维度的证据核验与多空信号评估。",
                "assigned_evidence_ids": _filter_eids(spec.recommended_evidences),
            }
        )
    return out


async def supervisor_node(state: ResearchState) -> dict[str, Any]:
    """
    STEP 02: Supervisor Agent dynamically selects pre-defined Sub-Agents and assigns isolated evidence slices.
    Also handles targeted re-dispatch when Quality Gate loops back on failure.
    """
    session_id = state["session_id"]
    event_bus.check_cancelled(session_id)

    reanalysis_count = state.get("reanalysis_count", 0)
    review_feedback = state.get("review_feedback", "")
    retry_agent_ids = state.get("retry_agent_ids") or []
    horizon = state.get("horizon", "1w")
    focus = state.get("analysis_focus", "comprehensive")
    snapshot = EvidenceSnapshot.model_validate(state["evidence_snapshot"])
    valid_eids = [e.evidence_id for e in snapshot.evidences]

    await event_bus.publish(
        session_id,
        "stage_update",
        {
            "stage": 3,
            "title": "主管任务分配",
            "status": "running",
            "reanalysis_count": reanalysis_count,
            "detail": (
                f"正在根据打回意见定向重派子 Agent (第 {reanalysis_count} 次重析)…"
                if reanalysis_count > 0
                else "主管 Agent 正在评估周期特征并动态挑选专业子 Agent…"
            ),
        },
    )

    gateway = get_model_gateway()
    msgs = build_supervisor_messages(
        user_query=state["user_query"],
        horizon=horizon,
        analysis_focus=focus,
        snapshot=snapshot,
        pool_catalog=get_subagent_pool_catalog(),
        reanalysis_count=reanalysis_count,
        review_feedback=review_feedback,
        retry_agent_ids=retry_agent_ids,
    )

    assignments: list[dict[str, Any]] = []
    rationale = ""
    async with trace_span("STEP_02_主管动态派单", f"supervisor_round_{reanalysis_count}") as span:
        try:
            plan, meta = await gateway.ainvoke_structured(msgs, SupervisorPlan, tier="primary")
            span.model_used = meta.model_used
            span.fallback_from = meta.fallback_from
            span.tokens = meta.total_tokens
            rationale = plan.selection_rationale

            seen: set[str] = set()
            for item in plan.assignments:
                if item.agent_id in PREDEFINED_SUBAGENTS and item.agent_id not in seen:
                    seen.add(item.agent_id)
                    eids = [e for e in item.assigned_evidence_ids if e in valid_eids]
                    if not eids:
                        eids = [
                            e for e in PREDEFINED_SUBAGENTS[item.agent_id].recommended_evidences if e in valid_eids
                        ] or valid_eids[:2]
                    assignments.append(
                        {
                            "agent_id": item.agent_id,
                            "agent_name": PREDEFINED_SUBAGENTS[item.agent_id].name,
                            "task_instruction": item.task_instruction,
                            "assigned_evidence_ids": eids,
                        }
                    )
        except Exception:
            assignments = []

        if not assignments:
            assignments = _default_fallback_assignments(horizon, focus, valid_eids)
            for a in assignments:
                a["agent_name"] = PREDEFINED_SUBAGENTS[a["agent_id"]].name
            rationale = rationale or "按周期与分析偏好采用标准专业子 Agent 组合。"

        # If on reanalysis loop and retry_agent_ids specified, ensure those retry targets are included
        if reanalysis_count > 0 and retry_agent_ids:
            present = {a["agent_id"] for a in assignments}
            for rid in retry_agent_ids:
                if rid in PREDEFINED_SUBAGENTS and rid not in present:
                    spec = PREDEFINED_SUBAGENTS[rid]
                    eids = [e for e in spec.recommended_evidences if e in valid_eids] or valid_eids[:2]
                    assignments.append(
                        {
                            "agent_id": rid,
                            "agent_name": spec.name,
                            "task_instruction": f"根据质量审核反馈修正分析：{review_feedback}",
                            "assigned_evidence_ids": eids,
                        }
                    )

        span.detail = {
            "reanalysis_count": reanalysis_count,
            "activated_agents": [a["agent_id"] for a in assignments],
        }

    await event_bus.publish(
        session_id,
        "supervisor_assigned",
        {
            "stage": 3,
            "reanalysis_count": reanalysis_count,
            "rationale": rationale,
            "assignments": assignments,
            "detail": f"主管动态启用 {len(assignments)} 个子 Agent：{', '.join(a['agent_name'] for a in assignments)}",
        },
    )
    await event_bus.publish(
        session_id,
        "stage_update",
        {
            "stage": 4,
            "title": "专业 Agent 并行分析",
            "status": "running",
            "detail": f"{len(assignments)} 个预定义子 Agent 正在各自独立上下文中并行分析…",
        },
    )

    return {
        "supervisor_rationale": rationale,
        "active_assignments": assignments,
    }


def dispatch_subagents_edges(state: ResearchState) -> list[Send]:
    """LangGraph Send fan-out: dispatches each activated Sub-Agent with its own isolated worker input."""
    assignments = state.get("active_assignments") or []
    sends: list[Send] = []
    for item in assignments:
        payload: SubAgentWorkerInput = {
            "session_id": state["session_id"],
            "horizon": state.get("horizon", "1w"),
            "attempt_round": state.get("reanalysis_count", 0),
            "agent_id": item["agent_id"],
            "task_instruction": item["task_instruction"],
            "assigned_evidence_ids": item["assigned_evidence_ids"],
            "evidence_snapshot": state["evidence_snapshot"],
        }
        sends.append(Send("subagent_worker", payload))
    return sends


async def subagent_worker_node(worker_input: SubAgentWorkerInput) -> dict[str, Any]:
    """
    STEP 03 Worker: Runs ONE pre-defined Sub-Agent in an isolated local context and merges its report
    into shared ResearchState['analyst_reports'] via merge_dict_reducer.
    """
    session_id = worker_input["session_id"]
    agent_id = worker_input["agent_id"]
    event_bus.check_cancelled(session_id)

    spec = PREDEFINED_SUBAGENTS[agent_id]
    snapshot = EvidenceSnapshot.model_validate(worker_input["evidence_snapshot"])

    await event_bus.publish(
        session_id,
        "subagent_started",
        {
            "agent_id": agent_id,
            "agent_name": spec.name,
            "attempt_round": worker_input["attempt_round"],
            "assigned_evidence_ids": worker_input["assigned_evidence_ids"],
        },
    )

    report, local_preview, model_used, dur_ms = await spec.analyze_isolated(
        horizon=worker_input["horizon"],
        task_instruction=worker_input["task_instruction"],
        assigned_evidence_ids=worker_input["assigned_evidence_ids"],
        snapshot=snapshot,
    )
    rep_dict = report.model_dump()

    run_log = {
        "attempt_round": worker_input["attempt_round"],
        "agent_id": agent_id,
        "agent_name": spec.name,
        "assigned_task": worker_input["task_instruction"],
        "assigned_evidence_ids": local_preview["assigned_evidence_ids"],
        "local_context_preview": local_preview,
        "report": rep_dict,
        "duration_ms": dur_ms,
        "model_used": model_used,
    }

    await event_bus.publish(
        session_id,
        "subagent_completed",
        {
            "agent_id": agent_id,
            "agent_name": spec.name,
            "attempt_round": worker_input["attempt_round"],
            "report": rep_dict,
            "local_context_preview": local_preview,
            "duration_ms": dur_ms,
        },
    )

    return {
        "analyst_reports": {agent_id: rep_dict},
        "subagent_run_logs": [run_log],
    }
