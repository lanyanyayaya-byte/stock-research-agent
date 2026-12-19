from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class IntentParseResult(BaseModel):
    stock_Hint: str = Field(default="", description="用户提及的股票名称或代码，如 '北方华创' 或 '600519'")
    horizon: Literal["1w", "1m"] = Field(default="1w", description="预测周期：1w 代表未来一周，1m 代表未来一月")
    analysis_focus: Literal["comprehensive", "technical", "fundamental"] = Field(
        default="comprehensive", description="用户问题侧重点"
    )
    core_question: str = Field(default="", description="提炼后的核心研判诉求")
    compliance_blocked: bool = Field(default=False, description="是否命中索要内幕信息/操纵股价等违规诉求")
    compliance_reason: str = Field(default="", description="若违规，说明拦截原因")


class SubAgentTaskAssignment(BaseModel):
    agent_id: Literal["technical", "fundamental", "catalyst", "sentiment"]
    task_instruction: str = Field(description="下发给该预定义子 Agent 的针对性研究子任务")
    assigned_evidence_ids: list[str] = Field(description="仅分配给该子 Agent 的证据编号列表，如 ['E01', 'E02']")


class SupervisorPlan(BaseModel):
    selection_rationale: str = Field(description="为什么针对当前周期(1w/1m)与需求启用这些子 Agent")
    assignments: list[SubAgentTaskAssignment] = Field(description="本轮动态选择启用的子 Agent 与任务分配清单")


class SubAgentReport(BaseModel):
    agent_id: str = ""
    agent_name: str = ""
    stance: Literal["看多", "偏多", "中性", "偏空", "看空"] = "中性"
    confidence_score: int = Field(default=70, ge=0, le=100)
    core_finding: str = Field(description="核心结论（1-2句话直击结论）")
    detailed_analysis: str = Field(description="基于所分配局部证据的专业分析论证，关键数据必须与事实底表一致")
    key_points: list[str] = Field(default_factory=list, description="2-4条结构化要点")
    risk_notes: str = Field(default="", description="本维度观察到的潜在风险或局限")
    cited_evidence_ids: list[str] = Field(default_factory=list, description="引用的证据编号列表，如 ['E01', 'E02']")


class QualityGateDecision(BaseModel):
    passed: bool = Field(description="汇总审核是否通过")
    review_summary: str = Field(description="对各子 Agent 报告与《核心事实底表》一致性、证据关联度的审核总评")
    issues: list[str] = Field(default_factory=list, description="发现的数值矛盾、无源臆测或维度缺失问题列表")
    retry_agent_ids: list[Literal["technical", "fundamental", "catalyst", "sentiment"]] = Field(
        default_factory=list, description="若不通过，需打回由主管定向重派的子 Agent ID 列表"
    )


class DebateTurn(BaseModel):
    stance_title: str = Field(description="本轮发言的核心论点标题（简明有力）")
    argument_text: str = Field(description="结合初始证据包并直接回应对方质疑的深度论述")
    rebuttal_points: list[str] = Field(default_factory=list, description="针对对方逻辑或风险点的 2-3 条具体反驳/修正")
    cited_evidence_ids: list[str] = Field(default_factory=list, description="支撑本轮论点的证据编号列表，如 ['E01', 'E03']")


class EvidenceBackedFactor(BaseModel):
    point: str = Field(description="一条具体依据或风险限制因素")
    evidence_ids: list[str] = Field(default_factory=list, description="对应支撑证据 ID，如 ['E01']")


class FinalVerdict(BaseModel):
    direction_rating: Literal["看涨", "震荡偏强", "中性震荡", "震荡偏弱", "看跌"] = Field(
        description="针对目标周期（未来一周或未来一月）的最终涨跌方向判断"
    )
    confidence: Literal["高", "中等", "偏低"] = Field(default="中等", description="综合证据完备度与多空分歧后的置信度")
    executive_summary: str = Field(description="200字左右的核心综合裁决摘要，融合多空交锋共识与决定性证据")
    bull_factors: list[EvidenceBackedFactor] = Field(default_factory=list, description="核心支持/看涨依据（3-4条）")
    bear_factors: list[EvidenceBackedFactor] = Field(default_factory=list, description="核心限制/下行风险因素（3-4条）")
    support_level: float | None = Field(default=None, description="关键前复权支撑观察位（元）")
    resistance_level: float | None = Field(default=None, description="关键前复权阻力观察位（元）")
    invalidation_conditions: list[str] = Field(
        default_factory=list, description="逻辑证伪条件：未来1周/1月内出现什么具体量价或事件信号则本判断失效"
    )
    risk_warning: str = Field(
        default="本报告由多智能体系统基于公开前复权行情与披露数据自动生成，仅供投研辅助参考，不构成任何投资建议。"
    )
