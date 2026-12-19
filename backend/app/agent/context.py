from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from app.schemas.evidence import EvidenceSnapshot

HORIZON_LABELS = {
    "1w": "未来一周（1W · 5个交易日短线波段研判）",
    "1m": "未来一月（1M · 20个交易日中期趋势研判）",
}


def build_supervisor_messages(
    *,
    user_query: str,
    horizon: str,
    analysis_focus: str,
    snapshot: EvidenceSnapshot,
    pool_catalog: list[dict[str, Any]],
    reanalysis_count: int = 0,
    review_feedback: str = "",
    retry_agent_ids: list[str] | None = None,
) -> list[BaseMessage]:
    """Assemble context for Supervisor Agent to dynamically pick Sub-Agents and slice evidence IDs."""
    horizon_desc = HORIZON_LABELS.get(horizon, horizon)
    avail_evidences = "\n".join(
        [f"- {e.evidence_id} [{e.title}] (状态={e.status}): {e.summary}" for e in snapshot.evidences]
    )
    pool_desc = json.dumps(pool_catalog, ensure_ascii=False, indent=2)

    retry_block = ""
    if reanalysis_count > 0 and review_feedback:
        retry_block = (
            f"\n【⚠️ 质量门控打回重新分析指令（第 {reanalysis_count} 次重析）】\n"
            f"- 审核驳回原因: {review_feedback}\n"
            f"- 建议定向重派/补派的子 Agent: {retry_agent_ids or '请根据驳回原因指定'}\n"
            "请仅激活需要修正或补充的子 Agent，并在 task_instruction 中明确要求其修正上述问题！"
        )

    sys_msg = SystemMessage(
        content=(
            "你是多智能体投研系统的【主管 Agent（Supervisor）】。\n"
            "你的职责是根据用户的研判周期（1周或1月）、分析偏好及已集中采集好的只读证据目录，"
            "从提前定义好的专业子 Agent 池中【动态选择本轮需要启用的子 Agent】，并为每个被选中的子 Agent 分配具体的子任务和它所需的局部证据 ID（assigned_evidence_ids）。\n"
            "调度原则：\n"
            "1. 分析深度为 'technical'（偏技术与资金）时，优先启用 technical 与 sentiment（有重大事件可加 catalyst）；\n"
            "2. 分析深度为 'fundamental'（偏基本面与催化）时，优先启用 fundamental 与 catalyst（可辅以 technical 校验位置）；\n"
            "3. 分析深度为 'comprehensive'（综合分析）时：\n"
            "   - 若周期为 '1w'（未来一周），重点启用 technical、sentiment、catalyst，若估值极端或处于财报窗口一并启用 fundamental；\n"
            "   - 若周期为 '1m'（未来一月），建议全量启用 technical、fundamental、catalyst、sentiment 四维协同；\n"
            "4. 只把与该子 Agent 专业直接相关的 evidence_ids 分配给它（实现局部上下文隔离，避免无关信息干扰）；\n"
            "5. 至少启用 2 个子 Agent（若处于质量审核打回重析轮次，则可仅定向重派需修正的 1~2 个子 Agent）。"
        )
    )

    human_msg = HumanMessage(
        content=(
            f"用户原始需求: {user_query}\n"
            f"研判周期: {horizon_desc}\n"
            f"分析侧重偏好: {analysis_focus}\n\n"
            f"{snapshot.fact_sheet.to_compact_prompt_block()}\n\n"
            f"【快照可用只读证据清单 ({snapshot.snapshot_id})】:\n{avail_evidences}\n\n"
            f"【提前定义可调用的专业子 Agent 池】:\n{pool_desc}\n"
            f"{retry_block}"
        )
    )
    return [sys_msg, human_msg]


def build_subagent_isolated_messages(
    *,
    agent_id: str,
    agent_name: str,
    system_prompt: str,
    horizon: str,
    task_instruction: str,
    assigned_evidence_ids: list[str],
    snapshot: EvidenceSnapshot,
) -> tuple[list[BaseMessage], dict[str, Any]]:
    """
    Build STRICTLY ISOLATED local context for a single Sub-Agent:
    - Receives ONLY FactSheet + Supervisor's task_instruction + its assigned EvidenceItem slices.
    - Sees ZERO peer sub-agent prompts/outputs and has ZERO external tools (tools=[]).
    """
    ev_map = snapshot.get_evidence_map()
    effective_ids = [eid for eid in assigned_evidence_ids if eid in ev_map]
    if not effective_ids and snapshot.evidences:
        effective_ids = [snapshot.evidences[0].evidence_id]

    sliced_blocks: list[str] = []
    for eid in effective_ids:
        ev = ev_map[eid]
        metrics_json = json.dumps(ev.metrics, ensure_ascii=False)
        raw_preview = json.dumps(ev.raw_items[:8], ensure_ascii=False) if ev.raw_items else "[]"
        sliced_blocks.append(
            f"=== 证据 {ev.evidence_id}: {ev.title} ===\n"
            f"信源: {ev.source} | 采集时间: {ev.captured_at} | 状态: {ev.status}\n"
            f"摘要: {ev.summary}\n"
            f"结构化指标: {metrics_json}\n"
            f"明细条目样本: {raw_preview}"
        )

    evidence_text = "\n\n".join(sliced_blocks)
    horizon_desc = HORIZON_LABELS.get(horizon, horizon)

    human_content = (
        f"【研判标的】: {snapshot.stock_name} ({snapshot.symbol})\n"
        f"【目标研判周期】: {horizon_desc}\n"
        f"【主管分配给你的专属任务】: {task_instruction}\n\n"
        f"{snapshot.fact_sheet.to_compact_prompt_block()}\n\n"
        f"【分配给你的专属局部证据切片（快照 {snapshot.snapshot_id}）】:\n{evidence_text}\n\n"
        f"请严格仅基于上述局部证据完成你的专业分析，并在 cited_evidence_ids 中引用真实证据编号（可选范围: {effective_ids}）。"
    )

    local_preview = {
        "agent_id": agent_id,
        "agent_name": agent_name,
        "snapshot_id": snapshot.snapshot_id,
        "horizon": horizon,
        "task": task_instruction,
        "assigned_evidence_ids": effective_ids,
        "tools_mounted": [],
        "peer_context_isolated": True,
        "fact_sheet_anchored": True,
    }
    return [SystemMessage(content=system_prompt), HumanMessage(content=human_content)], local_preview


def format_verified_dossier(snapshot: EvidenceSnapshot, analyst_reports: dict[str, dict[str, Any]]) -> str:
    """Package approved Sub-Agent reports + FactSheet into the shared initial dossier for Bull & Bear Debate."""
    parts = [snapshot.fact_sheet.to_compact_prompt_block(), "\n【经质量门控核验通过的专业子 Agent 初审报告汇总】"]
    for aid, rep in analyst_reports.items():
        cites = ", ".join(rep.get("cited_evidence_ids", []))
        kp = "；".join(rep.get("key_points", []))
        parts.append(
            f"- [{rep.get('agent_name', aid)} | 立场:{rep.get('stance')} | 置信度:{rep.get('confidence_score')}% | 证据:{cites}]\n"
            f"  核心结论: {rep.get('core_finding')}\n"
            f"  关键论据: {kp}\n"
            f"  详细分析: {rep.get('detailed_analysis')}\n"
            f"  风险提示: {rep.get('risk_notes')}"
        )
    return "\n".join(parts)


def build_debate_messages(
    *,
    role: str,  # "bull" | "bear"
    horizon: str,
    round_no: int,
    total_rounds: int,
    verified_dossier: str,
    debate_transcript: list[dict[str, Any]],
    valid_evidence_ids: list[str],
) -> list[BaseMessage]:
    """Assemble shared initial dossier + interactive turn-by-turn debate history for Bull or Bear Agent."""
    horizon_desc = HORIZON_LABELS.get(horizon, horizon)
    is_bull = role == "bull"
    role_title = "看涨 Agent（多头研究员）" if is_bull else "看跌 Agent（空头与风险研究员）"

    sys_msg = SystemMessage(
        content=(
            f"你是多空辩论环节的【{role_title}】。\n"
            "你与对手共享同一份经质量门控审核通过的《核心事实底表》与《专业初审证据包》，且均不挂载任何外部工具（严禁编造快照外的数据）。\n"
            f"当前针对目标股票在【{horizon_desc}】的涨跌方向展开第 {round_no}/{total_rounds} 轮交互讨论：\n"
            + (
                "- 作为看涨 Agent：挖掘支撑未来 1周/1月 上涨或企稳的核心量价、资金、业绩或催化证据；若空头已发言，必须逐条直面并反驳空头最尖锐的质疑，对确实存在的不确定性做出条件性修正而非盲目死多。"
                if is_bull
                else "- 作为看跌 Agent：审视多头论点中的逻辑脆弱点、技术阻力、资金分歧、估值压力或事件兑现不确定性；必须直接针对看涨 Agent 刚刚提出的论据进行针锋相对的挑刺与压力测试，拒绝泛泛而谈。"
            )
            + f"\n所有论据必须在 cited_evidence_ids 中引用有效证据编号（有效范围: {valid_evidence_ids}）。"
        )
    )

    history_str = "（当前为第 1 轮首发立论，尚无前序交锋）"
    if debate_transcript:
        lines = []
        for turn in debate_transcript:
            sp_label = "🐂 看涨 Agent" if turn["speaker"] == "bull" else "🐻 看跌 Agent"
            cites = ", ".join(turn.get("cited_evidence_ids", []))
            rebs = "；".join(turn.get("rebuttal_points", []))
            lines.append(
                f"【第 {turn['round_no']} 轮 · {sp_label}】{turn['stance_title']} (引用: {cites})\n"
                f"论述: {turn['argument_text']}\n"
                f"交锋要点: {rebs}"
            )
        history_str = "\n\n".join(lines)

    human_msg = HumanMessage(
        content=(
            f"【研判周期】: {horizon_desc}\n\n"
            f"【多空共享初始信息包】:\n{verified_dossier}\n\n"
            f"【截至目前的多空交互辩论记录】:\n{history_str}\n\n"
            f"请输出你在第 {round_no} 轮的发言。"
        )
    )
    return [sys_msg, human_msg]
