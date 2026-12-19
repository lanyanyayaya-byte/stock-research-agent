from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.agent.context import HORIZON_LABELS
from app.agent.state import ResearchState
from app.core.llm_gateway import get_model_gateway
from app.core.tracing import trace_span
from app.schemas.agents import FinalVerdict
from app.schemas.evidence import EvidenceSnapshot
from app.services.events import event_bus


async def verdict_agent_node(state: ResearchState) -> dict[str, Any]:
    """
    STEP 06: Adjudicator / Verdict Agent synthesizes FactSheet, approved specialist reports,
    and full Bull <==> Bear debate transcript into FinalVerdict for export.
    """
    session_id = state["session_id"]
    event_bus.check_cancelled(session_id)

    await event_bus.publish(
        session_id,
        "stage_update",
        {
            "stage": 7,
            "title": "最终判断",
            "status": "running",
            "detail": "裁决判断 Agent 正在权衡多空证据强度并生成最终研究报告…",
        },
    )

    horizon = state.get("horizon", "1w")
    horizon_desc = HORIZON_LABELS.get(horizon, horizon)
    snapshot = EvidenceSnapshot.model_validate(state["evidence_snapshot"])
    valid_eids = [e.evidence_id for e in snapshot.evidences]

    debate_lines = []
    for t in state.get("debate_transcript") or []:
        sp = "看涨 Agent" if t["speaker"] == "bull" else "看跌 Agent"
        cites = ", ".join(t.get("cited_evidence_ids", []))
        rebs = "；".join(t.get("rebuttal_points", []))
        debate_lines.append(
            f"[第{t['round_no']}轮 · {sp}] {t['stance_title']} ({cites})\n"
            f"论述: {t['argument_text']}\n反驳/修正要点: {rebs}"
        )
    debate_block = "\n\n".join(debate_lines)

    msgs = [
        SystemMessage(
            content=(
                "你是多智能体投研委员会的最高【裁决判断 Agent（Verdict Adjudicator）】。\n"
                f"你的任务是针对目标股票在【{horizon_desc}】内的涨跌走势给出客观、克制、证据严密的最终裁决：\n"
                "1. 综合权衡看涨与看跌双方在多轮辩论中的论据含金量——重点采纳有硬核快照数据支撑、经受住对方反驳的论点，剔除缺乏数据验证的假设；\n"
                "2. 从 ['看涨', '震荡偏强', '中性震荡', '震荡偏弱', '看跌'] 五档中给出唯一明确评级（direction_rating）与置信度；\n"
                "3. 每一条看涨支持依据（bull_factors）与看跌限制因素（bear_factors）都必须绑定有效证据编号（evidence_ids 范围: "
                f"{valid_eids}）；\n"
                "4. 给出符合《核心事实底表》前复权价格与 ATR 波幅区间的关键支撑观察位（support_level）、阻力观察位（resistance_level），"
                "以及明确的【逻辑证伪条件】（invalidation_conditions，例如跌破某关键均线/支撑位或某催化落空则结论失效）。"
            )
        ),
        HumanMessage(
            content=(
                f"用户原始问题: {state['user_query']}\n"
                f"目标研判周期: {horizon_desc}\n\n"
                f"【初审报告与核心事实底表】:\n{state['verified_dossier']}\n\n"
                f"【看涨 ⇄ 看跌完整交互辩论记录】:\n{debate_block}\n\n"
                "请输出最终结构化裁决报告。"
            )
        ),
    ]

    gateway = get_model_gateway()
    async with trace_span("STEP_06_终审裁决报告", "verdict_agent") as span:
        verdict, meta = await gateway.ainvoke_structured(msgs, FinalVerdict, tier="primary")
        span.model_used = meta.model_used
        span.fallback_from = meta.fallback_from
        span.tokens = meta.total_tokens
        span.detail = {"direction_rating": verdict.direction_rating, "confidence": verdict.confidence}

    # Ensure support/resistance fallback to FactSheet objective references if omitted
    if verdict.support_level is None:
        verdict.support_level = snapshot.fact_sheet.support_ref
    if verdict.resistance_level is None:
        verdict.resistance_level = snapshot.fact_sheet.resistance_ref

    for bf in verdict.bull_factors:
        bf.evidence_ids = [c for c in bf.evidence_ids if c in valid_eids] or valid_eids[:1]
    for rf in verdict.bear_factors:
        rf.evidence_ids = [c for c in rf.evidence_ids if c in valid_eids] or valid_eids[:1]

    verdict_dict = verdict.model_dump()
    return {"final_verdict": verdict_dict}
