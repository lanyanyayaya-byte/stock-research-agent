from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.agent.context import format_verified_dossier
from app.agent.state import ResearchState
from app.config import get_settings
from app.core.llm_gateway import get_model_gateway
from app.core.tracing import get_current_trace, trace_span
from app.schemas.agents import QualityGateDecision
from app.schemas.evidence import EvidenceSnapshot
from app.services.events import event_bus


def _deterministic_audit(snapshot: EvidenceSnapshot, reports: dict[str, dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Deterministic Python rule checks before LLM quality gate review."""
    issues: list[str] = []
    retry_ids: list[str] = []
    valid_eids = set(snapshot.get_evidence_map().keys())

    if not reports:
        issues.append("未收到任何专业子 Agent 的有效分析报告")
        return issues, ["technical", "sentiment"]

    for aid, rep in reports.items():
        cites = rep.get("cited_evidence_ids") or []
        if not cites or not any(c in valid_eids for c in cites):
            issues.append(f"{rep.get('agent_name', aid)} 未关联任何有效快照证据编号")
            retry_ids.append(aid)
        finding = str(rep.get("core_finding", "")).strip()
        detail = str(rep.get("detailed_analysis", "")).strip()
        if len(finding) < 6 or len(detail) < 15:
            issues.append(f"{rep.get('agent_name', aid)} 分析内容过于空洞简略")
            if aid not in retry_ids:
                retry_ids.append(aid)

    return issues, retry_ids


async def quality_gate_node(state: ResearchState) -> dict[str, Any]:
    """
    STEP 04: Aggregate Sub-Agent reports and perform Quality & FactSheet Consistency Review.
    - Not passed (and retries < MAX_REANALYSIS_RETRIES): loop back to Supervisor for targeted re-analysis.
    - Passed: lock verified_dossier and launch Bull <==> Bear interactive debate.
    """
    session_id = state["session_id"]
    event_bus.check_cancelled(session_id)

    settings = get_settings()
    reanalysis_count = state.get("reanalysis_count", 0)
    snapshot = EvidenceSnapshot.model_validate(state["evidence_snapshot"])
    reports = state.get("analyst_reports") or {}

    await event_bus.publish(
        session_id,
        "stage_update",
        {
            "stage": 5,
            "title": "汇总与质量审核",
            "status": "running",
            "detail": "正在核验各子 Agent 报告与《核心事实底表》数值一致性及证据关联度…",
        },
    )

    det_issues, det_retries = _deterministic_audit(snapshot, reports)
    gateway = get_model_gateway()

    async with trace_span("STEP_04_汇总质量审核", f"quality_gate_attempt_{reanalysis_count}") as span:
        reports_dump = json.dumps(reports, ensure_ascii=False, indent=2)
        msgs = [
            SystemMessage(
                content=(
                    "你是多智能体投研系统的【汇总判断与质量门控官（Quality Gate）】。\n"
                    "请严格对比《核心事实底表》与各专业子 Agent 提交的报告，审查以下 3 点：\n"
                    "1. 数值事实一致性：子 Agent 提到的现价、均线、PE-TTM 等核心数值是否与事实底表存在明显冲突，或者对标注为 MISSING 的缺失字段编造了虚假数字；\n"
                    "2. 证据支撑性：结论是否有明确的证据逻辑支撑，而非空洞套话；\n"
                    "3. 周期契合度：是否围绕目标研判周期给出了清晰判断。\n"
                    "注意：只要数据无篡改伪造、证据引用真实且逻辑自洽，即可判定 passed=true（不同子 Agent 之间观点偏多或偏空属于正常的市场分歧，应放行交给下一阶段多空辩论解决，不要因为正常的观点分歧而驳回！）。"
                )
            ),
            HumanMessage(
                content=(
                    f"目标周期: {'未来一周(1w)' if state.get('horizon') == '1w' else '未来一月(1m)'}\n"
                    f"确定性规则预检问题: {det_issues or '无'}\n\n"
                    f"{snapshot.fact_sheet.to_compact_prompt_block()}\n\n"
                    f"【各子 Agent 提交的分析报告】:\n{reports_dump}"
                )
            ),
        ]
        decision, meta = await gateway.ainvoke_structured(msgs, QualityGateDecision, tier="primary")
        span.model_used = meta.model_used
        span.fallback_from = meta.fallback_from
        span.tokens = meta.total_tokens

        all_issues = list(det_issues) + [i for i in decision.issues if i not in det_issues]
        passed = decision.passed and len(det_issues) == 0
        retry_agents = list(dict.fromkeys(det_retries + list(decision.retry_agent_ids)))

        span.detail = {
            "passed": passed,
            "attempt": reanalysis_count,
            "issues_count": len(all_issues),
            "retry_agents": retry_agents,
        }

    review_log = {
        "attempt_round": reanalysis_count,
        "passed": passed,
        "review_summary": decision.review_summary,
        "issues": all_issues,
        "retry_agents": retry_agents,
    }
    prev_logs = list(state.get("quality_review_logs") or [])
    prev_logs.append(review_log)

    can_retry = (not passed) and (reanalysis_count < settings.max_reanalysis_retries)

    if can_retry:
        trace_ctx = get_current_trace()
        if trace_ctx is not None:
            trace_ctx.reanalysis_triggered = True

        feedback_text = f"{decision.review_summary}；问题明细：{'；'.join(all_issues)}"
        await event_bus.publish(
            session_id,
            "quality_gate_rejected",
            {
                "stage": 5,
                "attempt_round": reanalysis_count + 1,
                "review_summary": decision.review_summary,
                "issues": all_issues,
                "retry_agents": retry_agents,
                "detail": f"汇总审核未通过，打回主管 Agent 重新分析（第 {reanalysis_count + 1} 次回环）",
            },
        )
        return {
            "quality_passed": False,
            "reanalysis_count": reanalysis_count + 1,
            "review_feedback": feedback_text,
            "retry_agent_ids": retry_agents or list(reports.keys())[:1],
            "quality_review_logs": prev_logs,
        }

    # Approved (or reached safety retry cap): lock verified_dossier for Bull <==> Bear debate
    dossier = format_verified_dossier(snapshot, reports)
    await event_bus.publish(
        session_id,
        "stage_update",
        {
            "stage": 5,
            "title": "汇总与质量审核",
            "status": "done",
            "passed": True,
            "review_summary": decision.review_summary,
            "detail": "汇总质量审核通过，已锁定初审证据包，启动多空交互辩论",
        },
    )
    await event_bus.publish(
        session_id,
        "stage_update",
        {
            "stage": 6,
            "title": "多空辩论",
            "status": "running",
            "detail": "看涨 Agent 与看跌 Agent 正在基于共享初始信息展开交互讨论…",
        },
    )

    return {
        "quality_passed": True,
        "review_feedback": decision.review_summary,
        "retry_agent_ids": [],
        "quality_review_logs": prev_logs,
        "verified_dossier": dossier,
    }


def route_after_quality_gate(state: ResearchState) -> str:
    if not state.get("quality_passed", True):
        return "supervisor"
    return "bull_agent"
