from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from app.agent.context import build_subagent_isolated_messages
from app.agent.subagents.catalyst import CATALYST_SYSTEM_PROMPT
from app.agent.subagents.fundamental import FUNDAMENTAL_SYSTEM_PROMPT
from app.agent.subagents.sentiment import SENTIMENT_SYSTEM_PROMPT
from app.agent.subagents.technical import TECHNICAL_SYSTEM_PROMPT
from app.core.llm_gateway import get_model_gateway
from app.core.tracing import trace_span
from app.schemas.agents import SubAgentReport
from app.schemas.evidence import EvidenceSnapshot


@dataclass(frozen=True)
class PredefinedSubAgent:
    """Pre-defined & pre-created specialist Sub-Agent (tools=[], isolated local context, writes to shared state)."""

    agent_id: str
    name: str
    specialty: str
    recommended_evidences: tuple[str, ...]
    system_prompt: str

    async def analyze_isolated(
        self,
        *,
        horizon: str,
        task_instruction: str,
        assigned_evidence_ids: list[str],
        snapshot: EvidenceSnapshot,
    ) -> tuple[SubAgentReport, dict[str, Any], str, float]:
        t0 = time.perf_counter()
        messages, local_preview = build_subagent_isolated_messages(
            agent_id=self.agent_id,
            agent_name=self.name,
            system_prompt=self.system_prompt,
            horizon=horizon,
            task_instruction=task_instruction,
            assigned_evidence_ids=assigned_evidence_ids,
            snapshot=snapshot,
        )
        gateway = get_model_gateway()
        async with trace_span("STEP_03_并行子Agent", f"subagent:{self.agent_id}") as span:
            report, meta = await gateway.ainvoke_structured(messages, SubAgentReport, tier="primary")
            span.model_used = meta.model_used
            span.fallback_from = meta.fallback_from
            span.tokens = meta.total_tokens
            span.detail = {
                "assigned_evidences": local_preview["assigned_evidence_ids"],
                "stance": report.stance,
            }

        valid_eids = set(snapshot.get_evidence_map().keys())
        cleaned_cites = [eid for eid in report.cited_evidence_ids if eid in valid_eids]
        if not cleaned_cites:
            cleaned_cites = [eid for eid in local_preview["assigned_evidence_ids"] if eid in valid_eids]

        report.agent_id = self.agent_id
        report.agent_name = self.name
        report.cited_evidence_ids = cleaned_cites
        dur_ms = round((time.perf_counter() - t0) * 1000, 1)
        return report, local_preview, meta.model_used, dur_ms


# Pre-created singleton pool at module startup
PREDEFINED_SUBAGENTS: dict[str, PredefinedSubAgent] = {
    "technical": PredefinedSubAgent(
        agent_id="technical",
        name="技术与盘口分析 Agent",
        specialty="前复权K线均线结构、MACD/RSI/KDJ/BOLL、ATR波动支撑阻力位及实时五档盘口量价配合",
        recommended_evidences=("E01", "E02"),
        system_prompt=TECHNICAL_SYSTEM_PROMPT,
    ),
    "fundamental": PredefinedSubAgent(
        agent_id="fundamental",
        name="基本面与估值分析 Agent",
        specialty="定期财务报表营收/净利同比增速、ROE、毛利率、经营现金流质量与官方 PE-TTM/PB 估值安全边际",
        recommended_evidences=("E03",),
        system_prompt=FUNDAMENTAL_SYSTEM_PROMPT,
    ),
    "catalyst": PredefinedSubAgent(
        agent_id="catalyst",
        name="行业与事件催化 Agent",
        specialty="交易所法定披露公告、个股正规研报资讯、财联社电报及 1周/1月 催化与利空事件窗口",
        recommended_evidences=("E05",),
        system_prompt=CATALYST_SYSTEM_PROMPT,
    ),
    "sentiment": PredefinedSubAgent(
        agent_id="sentiment",
        name="资金筹码与情绪分析 Agent",
        specialty="近1/5/20日主力与超大单净流入连续性、换手率、量比、五档挂单委比与短中期交易拥挤度",
        recommended_evidences=("E01", "E04"),
        system_prompt=SENTIMENT_SYSTEM_PROMPT,
    ),
}


def get_subagent_pool_catalog() -> list[dict[str, Any]]:
    return [
        {
            "agent_id": a.agent_id,
            "name": a.name,
            "specialty": a.specialty,
            "recommended_evidences": list(a.recommended_evidences),
        }
        for a in PREDEFINED_SUBAGENTS.values()
    ]
